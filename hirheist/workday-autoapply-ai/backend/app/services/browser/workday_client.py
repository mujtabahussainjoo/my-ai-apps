"""Playwright-based Workday job automation client.

Searches Workday career sites for job listings. Workday career sites follow a
predictable structure, so this client works against most tenants (e.g.
``https://<company>.wd1.myworkdayjobs.com/<site>``).
"""

import asyncio
import json
from dataclasses import dataclass

from playwright.async_api import Browser, Page, Playwright, async_playwright

from app.schemas.job import JobListing
from app.services.browser.parser import extract_description


@dataclass
class BrowserConfig:
    headless: bool = True
    timeout_ms: int = 30_000
    user_agent: str = (
        "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/131.0.0.0 Safari/537.36"
    )


class WorkdayClient:
    def __init__(
        self,
        headless: bool = True,
        timeout_ms: int = 30_000,
        proxy_url: str = "",
    ) -> None:
        self._config = BrowserConfig(headless=headless, timeout_ms=timeout_ms)
        self._proxy_url = proxy_url
        self._pw: Playwright | None = None
        self._browser: Browser | None = None

    async def __aenter__(self) -> "WorkdayClient":
        self._pw = await async_playwright().start()
        launch_kwargs: dict = {
            "headless": self._config.headless,
            "args": ["--disable-blink-features=AutomationControlled"],
        }
        if self._proxy_url:
            launch_kwargs["proxy"] = {"server": self._proxy_url}
        self._browser = await self._pw.chromium.launch(**launch_kwargs)
        return self

    async def __aexit__(self, *_exc: object) -> None:
        if self._browser:
            await self._browser.close()
        if self._pw:
            await self._pw.stop()

    async def _new_page(self) -> Page:
        assert self._browser is not None, "client must be used as an async context manager"
        context = await self._browser.new_context(
            user_agent=self._config.user_agent,
            locale="en-US",
            extra_http_headers={
                "Accept": (
                    "text/html,application/xhtml+xml,application/xml;q=0.9,"
                    "image/avif,image/webp,*/*;q=0.8"
                ),
                "Accept-Language": "en-US,en;q=0.9",
            },
        )
        await context.add_init_script(
            'Object.defineProperty(navigator, "webdriver", {get: () => undefined})'
        )
        page = await context.new_page()
        page.set_default_timeout(self._config.timeout_ms)
        return page

    @staticmethod
    def candidate_base_urls(company: str) -> list[str]:
        """Workday tenants live at either `<slug>.myworkdayjobs.com` or
        `<slug>.wdN.myworkdayjobs.com`; the last path segment is the site name
        chosen by each company. Build candidates and try each."""
        slug = company.strip()
        if slug.startswith("http"):
            return [slug]
        slug = slug.split("/")[0]
        candidates = []
        for domain in [
            f"{slug}.myworkdayjobs.com",
            f"{slug}.wd1.myworkdayjobs.com",
            f"{slug}.wd2.myworkdayjobs.com",
            f"{slug}.wd3.myworkdayjobs.com",
            f"{slug}.wd5.myworkdayjobs.com",
        ]:
            for site in [
                "careers", "jobs", "ExternalCareers", "External", "candidate",
                "ext", "workday", slug,
            ]:
                candidates.append(f"https://{domain}/en-US/{site}")
        return candidates

    async def _resolve_base_url(self, page: Page, company: str) -> str:
        candidates = self.candidate_base_urls(company)
        last_error: Exception | None = None
        blocked: int | None = None  # WAF status (429/406) if any
        for url in candidates:
            for attempt in range(2):
                try:
                    # "commit" returns the response status without aborting on 4xx.
                    response = await page.goto(url, wait_until="commit", timeout=15_000)
                    status = response.status if response else 0
                    if status == 429:
                        blocked = 429
                        await asyncio.sleep(5 * (attempt + 1))
                        continue
                    if status == 406:
                        blocked = 406
                        break
                    if status == 0:
                        # Redirect/JS refresh: response is None. Accept only if
                        # we actually landed on a Workday site.
                        await asyncio.sleep(2)
                        if page.url.startswith("http") and "myworkdayjobs.com" in page.url:
                            return page.url
                        last_error = RuntimeError(f"{url} redirected without a status")
                        break
                    if status and status < 400:
                        # Load the full page before scraping.
                        await page.goto(url, wait_until="domcontentloaded", timeout=15_000)
                        return url
                    last_error = RuntimeError(f"{url} returned HTTP {status}")
                    break
                except Exception as exc:  # noqa: BLE001
                    message = str(exc)
                    if "interrupted by another navigation" in message:
                        if page.url.startswith("http"):
                            return page.url
                        await asyncio.sleep(1)
                        continue
                    last_error = exc
                    break
        if blocked in (429, 406):
            raise ValueError(
                f"Workday's WAF blocked the request for '{company}' (HTTP {blocked}). "
                "This commonly happens from datacenter/server IPs. Set BROWSER_PROXY_URL "
                "in .env to a residential proxy, or run the app from a home network."
            )
        raise ValueError(
            f"Could not reach a Workday site for '{company}'. "
            "Tip: pass the full careers URL (e.g. https://nvidia.wd1.myworkdayjobs.com/en-US/nvidiacareers). "
            f"Last error: {last_error}"
        )

    async def search_jobs(
        self,
        keywords: str,
        location: str | None = None,
        company: str | None = None,
        limit: int = 20,
    ) -> list[JobListing]:
        """Search a Workday tenant for jobs and return normalized listings."""
        # If the user pasted a full Workday job/site URL, derive the tenant
        # base URL (https://<host>/en-US/<site>) and strip it from keywords.
        derived = self._derive_tenant(keywords)
        if derived:
            company = derived
            keywords = " ".join(
                part for part in keywords.split() if not part.startswith("http")
            ).strip()

        if not company:
            raise ValueError(
                "`company` (Workday tenant slug or careers URL) is required for search"
            )

        page = await self._new_page()
        listings: list[JobListing] = []
        try:
            base_url = await self._resolve_base_url(page, company)

            # Close cookie banner if present.
            for selector in ("button:has-text('Accept')", "button:has-text('I Accept')"):
                try:
                    await page.click(selector, timeout=2_000)
                    break
                except Exception:  # noqa: BLE001
                    continue

            search_input = page.locator("input[data-automation-id='keywordSearchInput']")
            try:
                await page.wait_for_selector(
                    "input[data-automation-id='keywordSearchInput']", timeout=15_000
                )
            except Exception:  # noqa: BLE001
                pass
            if await search_input.count():
                await search_input.fill(keywords)
                if location:
                    for loc_id in ("locationSearchInput", "locationInput"):
                        loc_input = page.locator(f"input[data-automation-id='{loc_id}']")
                        if await loc_input.count():
                            await loc_input.first.fill(location)
                            break
                # New UI uses `keywordSearchButton`; legacy uses `facetSearchButton`.
                clicked = False
                for btn_id in ("keywordSearchButton", "facetSearchButton"):
                    btn = page.locator(f"button[data-automation-id='{btn_id}']")
                    if await btn.count():
                        try:
                            await btn.first.click(timeout=5_000)
                            clicked = True
                            break
                        except Exception:  # noqa: BLE001
                            continue
                if not clicked:
                    await search_input.press("Enter")

            # Results load asynchronously on the new UI; wait for job cards.
            try:
                await page.wait_for_selector(
                    "[data-automation-id='jobTitle']", timeout=self._config.timeout_ms
                )
            except Exception:  # noqa: BLE001
                pass

            await self._extract_listings(page, listings, limit)
        finally:
            await page.context.close()

        return listings[:limit]

    async def _extract_listings(self, page: Page, listings: list[JobListing], limit: int) -> None:
        while len(listings) < limit:
            # Legacy UI: cards are <li> inside ul[data-automation-id='jobList'].
            cards = page.locator("ul[data-automation-id='jobList'] > li")
            count = await cards.count()

            if count == 0:
                # New UI: job titles are anchors anywhere in the results area.
                titles = page.locator("[data-automation-id='jobTitle']")
                count = await titles.count()
                if count == 0:
                    break

                for i in range(count):
                    if len(listings) >= limit:
                        return
                    link = titles.nth(i)
                    try:
                        title = (await link.inner_text()).strip()
                        href = await link.get_attribute("href")
                    except Exception:  # noqa: BLE001
                        continue
                    if not title or not href:
                        continue

                    # Find the enclosing card that carries locations/postedOn info.
                    card = link.locator(
                        "xpath=ancestor-or-self::*[descendant::*[@data-automation-id='locations'] or "
                        "descendant::*[@data-automation-id='postedOn']][1]"
                    )
                    location_text = None
                    posted_date = None
                    if await card.count():
                        try:
                            loc_el = card.first.locator("[data-automation-id='locations']")
                            if await loc_el.count():
                                location_text = self._strip_label(await loc_el.first.inner_text())
                        except Exception:  # noqa: BLE001
                            pass
                        try:
                            posted_el = card.first.locator("[data-automation-id='postedOn']")
                            if await posted_el.count():
                                posted_date = self._strip_label(await posted_el.first.inner_text())
                        except Exception:  # noqa: BLE001
                            pass

                    url = href if href.startswith("http") else f"{self._base_of(page)}{href}"
                    listings.append(
                        JobListing(
                            title=title,
                            company=self._company_of(page),
                            location=location_text,
                            url=url,
                            posted_date=posted_date,
                        )
                    )
                break

            for i in range(count):
                if len(listings) >= limit:
                    return
                card = cards.nth(i)
                try:
                    link = card.locator("a[data-automation-id='jobTitle']")
                    title = (await link.inner_text()).strip()
                    href = await link.get_attribute("href")
                except Exception:  # noqa: BLE001
                    continue
                if not href:
                    continue
                url = href if href.startswith("http") else f"{self._base_of(page)}{href}"

                location_text = None
                posted_date = None
                try:
                    info = card.locator("h6[data-automation-id='locations']")
                    if await info.count():
                        location_text = self._strip_label(await info.first.inner_text())
                except Exception:  # noqa: BLE001
                    pass
                try:
                    posted = card.locator("p[data-automation-id='postedOn']")
                    if await posted.count():
                        posted_date = self._strip_label(await posted.first.inner_text())
                except Exception:  # noqa: BLE001
                    pass

                listings.append(
                    JobListing(
                        title=title,
                        company=self._company_of(page),
                        location=location_text,
                        url=url,
                        posted_date=posted_date,
                    )
                )

            # Try to load more results ("Next" pagination).
            next_btn = page.locator(
                "button[aria-label='Next'], button[data-automation-id='paginationNextButton']"
            )
            try:
                if await next_btn.count() and await next_btn.first.is_enabled():
                    await next_btn.first.click()
                    await page.wait_for_load_state("domcontentloaded")
                    await asyncio.sleep(1)
                else:
                    break
            except Exception:  # noqa: BLE001
                break

    @staticmethod
    def _derive_tenant(text: str) -> str | None:
        """Extract the tenant base URL (`https://<host>/en-US/<site>`) from any
        Workday URL (career site, job posting, or apply page) embedded in text."""
        import re
        from urllib.parse import urlparse

        match = re.search(r"https?://[^\s\"'<]+", text or "")
        if not match:
            return None
        parsed = urlparse(match.group(0))
        if "myworkdayjobs.com" not in parsed.netloc:
            return None
        parts = parsed.path.split("/")
        # Expected: /en-US/<site>[...]; keep scheme://host/en-US/<site>
        if len(parts) >= 3 and parts[1] == "en-US" and parts[2]:
            return f"{parsed.scheme}://{parsed.netloc}/{parts[1]}/{parts[2]}"
        if parsed.path.startswith("/"):
            return f"{parsed.scheme}://{parsed.netloc}"
        return None

    @staticmethod
    def _strip_label(text: str) -> str:
        """Drop leading labels like 'locations' / 'posted on' that ship inside
        the element text on Workday cards."""
        lines = [line.strip() for line in text.splitlines() if line.strip()]
        for known in ("locations", "posted on", "posted date"):
            if lines and lines[0].lower() == known:
                return " ".join(lines[1:]).strip()
        return " ".join(lines).strip()

    @staticmethod
    def _base_of(page: Page) -> str:
        parts = page.url.split("?")[0].split("/")
        return "/".join(parts[:3])

    @staticmethod
    def _company_of(page: Page) -> str:
        return page.url.split("/")[2].split(".")[0]

    async def get_job_description(self, url: str) -> str:
        """Open a job posting URL and extract its description text."""
        page = await self._new_page()
        try:
            await page.goto(url, wait_until="domcontentloaded")
            for selector in (
                "div[data-automation-id='jobPostingDescription']",
                "[data-automation-id^='richTextArea.jobPosting.jobDescription']",
                "[data-automation-id='jobPosting']",
            ):
                try:
                    await page.wait_for_selector(selector, timeout=self._config.timeout_ms)
                    container = page.locator(selector)
                    raw = await container.first.inner_text()
                    text = extract_description(raw)
                    if text:
                        return text
                except Exception:  # noqa: BLE001
                    continue
            raise ValueError("Could not find job description on the posting page")
        finally:
            await page.context.close()

    async def login(self, page: Page, email: str, password: str) -> bool:
        """Log in to a Workday account on the sign-in page."""
        email_input = page.locator("input[data-automation-id='email']")
        await email_input.fill(email)
        password_input = page.locator("input[data-automation-id='password']")
        await password_input.fill(password)
        await page.click("button[data-automation-id='formSubmit']")
        try:
            await page.wait_for_selector("button[data-automation-id='signOut']", timeout=self._config.timeout_ms)
            return True
        except Exception:  # noqa: BLE001
            return False

    async def _fill_visible_fields(self, page: Page, fields: dict[str, str]) -> list[str]:
        """Fill any mapped form controls currently rendered on the page."""
        filled: list[str] = []
        for data_id, value in fields.items():
            if not value:
                continue
            locator = page.locator(f"[data-automation-id='{data_id}']:visible")
            if not await locator.count():
                continue
            element = locator.first
            try:
                tag = await element.evaluate("el => el.tagName.toLowerCase()")
                if tag in ("input", "textarea"):
                    await element.fill(value)
                    filled.append(data_id)
                elif tag == "select":
                    await element.select_option(label=value)
                    filled.append(data_id)
            except Exception:  # noqa: BLE001
                continue
        return filled

    async def _click(self, locator) -> bool:
        """Click with fallbacks. Workday's SPA modals often fail Playwright's
        actionability checks or vanish mid-click (which means success).
        Returns True if the element is gone after clicking (action likely taken)."""
        try:
            await locator.first.click(timeout=15_000)
            return False
        except Exception as exc:  # noqa: BLE001
            if "timeout" in str(exc).lower():
                try:
                    if not await locator.count() or not await locator.first.is_visible():
                        return True  # element vanished — the click landed
                except Exception:  # noqa: BLE001
                    return True
            try:
                await locator.first.evaluate("el => el.click()")
                return False
            except Exception:  # noqa: BLE001
                try:
                    return not await locator.first.is_visible()
                except Exception:  # noqa: BLE001
                    return True

    async def _maybe_sign_in(
        self, page: Page, creds: tuple[str, str] | None, fields: dict[str, str] | None = None
    ) -> bool:
        """Handle the account wall of the apply flow (sign-in or create-account
        modal). Returns True if an action was taken, False if no wall present."""
        # Sign-in modal (has both panels; create-account variant adds verifyPassword).
        has_email = await page.locator("input[data-automation-id='email']:visible").count()
        has_create = await page.locator("button[data-automation-id='createAccountSubmitButton']:visible").count()
        has_signin = await page.locator("button[data-automation-id='signInSubmitButton']:visible").count()
        if not (has_email and (has_create or has_signin)):
            return False

        fields = fields or {}
        if has_create and not self._create_attempted:
            # Create-account panel active. The SPA re-renders this modal and
            # clears values, so fill + submit atomically with retries, using
            # fresh locators each op. NEVER touch the 'beecatcher' honeypot.
            self._create_attempted = True
            for _attempt in range(3):
                try:
                    if fields.get("email"):
                        await page.locator("input[data-automation-id='email']:visible").first.fill(
                            fields["email"], timeout=3_000
                        )
                    for data_id in ("password", "verifyPassword", "passwordConfirm"):
                        pw_el = page.locator(f"input[data-automation-id='{data_id}']:visible")
                        if await pw_el.count() and fields.get(data_id):
                            await pw_el.first.fill(fields[data_id], timeout=3_000)
                    email_val = await page.locator(
                        "input[data-automation-id='email']:visible"
                    ).first.input_value(timeout=3_000)
                    if not email_val:
                        await page.wait_for_timeout(1_500)
                        continue
                    await self._click(page.locator(
                        "button[data-automation-id='createAccountSubmitButton']:visible"
                    ))
                    await page.wait_for_timeout(3_000)
                    if not await page.locator(
                        "button[data-automation-id='createAccountSubmitButton']:visible"
                    ).count():
                        return True
                except Exception:  # noqa: BLE001
                    await page.wait_for_timeout(1_500)
        if has_create and self._create_attempted:
            # Creation attempt done (account may now exist) — switch to the
            # sign-in panel and use the same email/password.
            try:
                link = page.locator("button[data-automation-id='signInLink']:visible")
                if await link.count():
                    await self._click(link)
                    await page.wait_for_timeout(2_000)
                    return True
            except Exception:  # noqa: BLE001
                pass
            return False

        if has_signin:
            # Prefer configured credentials, else the just-created account.
            # The SPA re-renders mid-action, so retry with fresh locators.
            email = creds[0] if creds else fields.get("email", "")
            password = creds[1] if creds else fields.get("password", "")
            if email and password:
                for _attempt in range(3):
                    try:
                        await page.locator("input[data-automation-id='email']:visible").first.fill(
                            email, timeout=5_000
                        )
                        await page.locator("input[data-automation-id='password']:visible").first.fill(
                            password, timeout=5_000
                        )
                        await self._click(
                            page.locator("button[data-automation-id='signInSubmitButton']:visible")
                        )
                        await page.wait_for_timeout(4_000)
                        if not await page.locator(
                            "button[data-automation-id='signInSubmitButton']:visible"
                        ).count():
                            return True  # panel gone — signed in
                    except Exception:  # noqa: BLE001
                        await page.wait_for_timeout(1_500)
            return False

        # Sign-in panel without creds: switch to the create-account panel.
        if has_signin and not has_create:
            try:
                link = page.locator("button[data-automation-id='createAccountLink']:visible")
                if await link.count():
                    await link.first.click()
                    await page.wait_for_timeout(2_000)
                    return True
            except Exception:  # noqa: BLE001
                pass

        # Fallback: try to skip sign-in / continue as guest.
        for selector in (
            "a[data-automation-id='skipSignInLink']",
            "button[data-automation-id='skipSignIn']",
            "a:has-text('Skip')",
        ):
            try:
                el = page.locator(selector)
                if await el.count() and await el.first.is_visible():
                    await el.first.click()
                    await page.wait_for_timeout(2_000)
                    return True
            except Exception:  # noqa: BLE001
                continue
        return False

    async def apply_to_job(
        self,
        url: str,
        fields: dict[str, str],
        upload_path: str | None = None,
        creds: tuple[str, str] | None = None,
    ) -> tuple[bool, list[str]]:
        """Drive Workday's multi-step apply wizard: fill fields, upload resume,
        advance through pages, and submit. Returns (submitted, step log)."""
        page = await self._new_page()
        steps: list[str] = []
        try:
            await page.goto(url, wait_until="domcontentloaded")
            # Accept the cookie notice first — it gates SPA interactions.
            try:
                await page.click("button[data-automation-id='legalNoticeAcceptButton']", timeout=5_000)
                steps.append("accepted cookies")
            except Exception:  # noqa: BLE001
                pass
            # If this is the job posting page, find the Apply entry point.
            try:
                await page.wait_for_selector(
                    "button[data-automation-id='applyButton'], a[data-automation-id='applyButton'], "
                    "a[data-automation-id='adventureButton'], a:text-is('Apply')",
                    timeout=15_000,
                )
            except Exception:  # noqa: BLE001
                pass
            apply_btn = page.locator(
                "button[data-automation-id='applyButton'], a[data-automation-id='applyButton'], "
                "a[data-automation-id='adventureButton'], a:text-is('Apply'), button:text-is('Apply')"
            )
            if "/apply" not in url:
                # The apply route is SPA-internal: /apply redirects back to the
                # posting on a full load, but /apply/autofillWithResume loads
                # the wizard directly. Try that first, then a real click.
                target = url.rstrip("/") + "/apply/autofillWithResume"
                await page.goto(target, wait_until="domcontentloaded")
                steps.append("opened apply flow via /apply/autofillWithResume")
                if "/apply" not in page.url:
                    before = set(page.context.pages)
                    if await apply_btn.count():
                        await apply_btn.first.click(timeout=5_000)
                        steps.append("clicked Apply button")
                        await page.wait_for_timeout(5_000)
                        new_pages = [p for p in page.context.pages if p not in before]
                        if new_pages:
                            page = new_pages[0]
                            steps.append("switched to apply-flow tab")
                    await page.wait_for_load_state("domcontentloaded")
            # The apply flow is an SPA: wait out its loading page.
            try:
                await page.wait_for_selector(
                    "[data-automation-id='applyFlowLoadingPage']", state="detached", timeout=45_000
                )
            except Exception:  # noqa: BLE001
                pass
            await page.wait_for_timeout(3_000)
            uploaded = False
            idle_turns = 0
            self._create_attempted = False

            for _step in range(30):
                if "/login" in page.url:
                    # Creation bounced us to a login shell that never renders;
                    # reload the apply flow (the account now exists).
                    await page.goto(url, wait_until="domcontentloaded")
                    await page.wait_for_timeout(8_000)
                    continue
                # Wait for anything actionable (modal fields, upload, wizard
                # buttons) — the SPA renders controls slowly.
                try:
                    await page.wait_for_selector(
                        "input[data-automation-id='email']:visible, input[type='file']:visible, "
                        "button[data-automation-id='formSubmit'], button[data-automation-id='submit'], "
                        "button[data-automation-id='createAccountSubmitButton'], textarea",
                        timeout=20_000,
                    )
                except Exception:  # noqa: BLE001
                    pass
                await page.wait_for_timeout(1_000)

                filled = await self._fill_visible_fields(page, fields)
                if filled:
                    steps.append("filled: " + ", ".join(filled))

                if await self._maybe_sign_in(page, creds, fields):
                    continue

                if upload_path and not uploaded:
                    file_input = page.locator("input[type='file']:visible")
                    if await file_input.count():
                        try:
                            await file_input.first.set_input_files(upload_path)
                            uploaded = True
                            steps.append("uploaded resume")
                            await page.wait_for_timeout(3_000)
                        except Exception as exc:  # noqa: BLE001
                            steps.append(f"resume upload failed: {exc}")

                # Tick consent checkboxes (privacy policy etc.).
                try:
                    unchecked = page.locator("input[type='checkbox']:not(:checked):visible")
                    boxes = await unchecked.count()
                    for i in range(min(boxes, 3)):
                        await unchecked.nth(i).check()
                except Exception:  # noqa: BLE001
                    pass

                # Final submit?
                submit_btn = page.locator(
                    "button[data-automation-id='submit'], button:has-text('Submit Application')"
                )
                if await submit_btn.count() and await submit_btn.first.is_enabled():
                    await submit_btn.first.click()
                    steps.append("clicked submit")
                    try:
                        await page.wait_for_selector(
                            "[data-automation-id='applicationConfirmation'], "
                            "div:has-text('Thank you')",
                            timeout=20_000,
                        )
                        steps.append("confirmation detected")
                        return True, steps
                    except Exception:  # noqa: BLE001
                        await page.wait_for_timeout(3_000)
                        if await page.locator("[data-automation-id='applicationConfirmation']").count():
                            return True, steps
                        break

                # Advance to the next wizard page.
                advanced = False
                for selector in (
                    "button[data-automation-id='formSubmit']",
                    "button[aria-label='Next']",
                    "button:has-text('Next')",
                    "button:has-text('Continue')",
                    "button:has-text('Save and Continue')",
                ):
                    btn = page.locator(selector)
                    if await btn.count() and await btn.first.is_enabled():
                        try:
                            await btn.first.click()
                            advanced = True
                            await page.wait_for_load_state("domcontentloaded")
                            await page.wait_for_timeout(2_000)
                            break
                        except Exception:  # noqa: BLE001
                            continue
                if not advanced:
                    # Check whether we already reached a confirmation.
                    if await page.locator("[data-automation-id='applicationConfirmation']").count():
                        steps.append("confirmation detected")
                        return True, steps
                    idle_turns += 1
                    if idle_turns >= 6:
                        steps.append("no further action available; stopping")
                        break
                    continue

            return False, steps
        finally:
            await page.context.close()

    def serialize(self, listings: list[JobListing]) -> str:
        return json.dumps([l.model_dump() for l in listings], indent=2)


async def main_demo() -> None:  # pragma: no cover
    async with WorkdayClient(headless=True) as client:
        jobs = await client.search_jobs("software engineer", company="salesforce", limit=5)
        for job in jobs:
            print(job.title, job.url)


if __name__ == "__main__":  # pragma: no cover
    asyncio.run(main_demo())
