"""End-to-end test of WorkdayClient.search_jobs against a local mock Workday page.

Run inside the backend container:
    docker exec workday-backend python3 /app/tests/test_mock_search.py
"""

import asyncio
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

from playwright.async_api import async_playwright

from app.services.browser.workday_client import WorkdayClient

MOCK_SITE = """
<!DOCTYPE html><html><head><title>Mock Careers</title></head><body>
<ul data-automation-id="jobList">
  <li><a data-automation-id="jobTitle" href="/en-US/mockcareers/job/111">Backend Engineer</a>
      <h6 data-automation-id="locations">San Francisco, CA</h6>
      <p data-automation-id="postedOn">Posted Today</p></li>
  <li><a data-automation-id="jobTitle" href="/en-US/mockcareers/job/222">Data Scientist</a>
      <h6 data-automation-id="locations">Remote</h6>
      <p data-automation-id="postedOn">Posted 3 Days Ago</p></li>
  <li><a data-automation-id="jobTitle" href="/en-US/mockcareers/job/333">Frontend Engineer</a>
      <h6 data-automation-id="locations">Austin, TX</h6></li>
</ul>
</body></html>
"""


class MockHandler(BaseHTTPRequestHandler):
    def do_GET(self):  # noqa: N802
        self.send_response(200)
        self.send_header("Content-Type", "text/html")
        self.end_headers()
        self.wfile.write(MOCK_SITE.encode())

    def log_message(self, *_args):  # silence
        pass


def start_server():
    server = HTTPServer(("127.0.0.1", 8765), MockHandler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    return server


async def main() -> None:
    server = start_server()
    base = "http://127.0.0.1:8765/en-US/mockcareers"
    try:
        async with WorkdayClient(headless=True) as client:
            listings = await client.search_jobs("engineer", company=base, limit=10)
            assert len(listings) == 3, f"expected 3 listings, got {len(listings)}"
            assert listings[0].title == "Backend Engineer"
            assert listings[0].location == "San Francisco, CA"
            assert listings[0].posted_date == "Posted Today"
            assert listings[0].company == "127"
            assert listings[1].url.endswith("/job/222")

            desc_ok = True
            try:
                await client.get_job_description(base)
                desc_ok = False
            except Exception:  # noqa: BLE001
                desc_ok = True
            assert desc_ok, "get_job_description should fail on a page without jobPostingDescription"
    finally:
        server.shutdown()
    print("MOCK SEARCH TEST PASSED:", len(listings), "listings extracted")


if __name__ == "__main__":
    asyncio.run(main())
