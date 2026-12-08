# ---------------------------------------------------------------------------
# Next.js admin dashboard — multi-stage, non-root
# ---------------------------------------------------------------------------
FROM node:24-alpine AS deps
WORKDIR /srv/app
COPY frontend/admin-dashboard/package.json frontend/admin-dashboard/package-lock.json ./
RUN npm ci --legacy-peer-deps

FROM node:24-alpine AS builder
WORKDIR /srv/app
ENV NEXT_TELEMETRY_DISABLED=1
COPY --from=deps /srv/app/node_modules ./node_modules
COPY frontend/admin-dashboard ./
# NEXT_PUBLIC_* vars must be present at build time; defaults target local dev.
ARG NEXT_PUBLIC_API_URL=http://localhost:8000
ENV NEXT_PUBLIC_API_URL=$NEXT_PUBLIC_API_URL
RUN npm run build

FROM node:24-alpine AS runtime
WORKDIR /srv/app
ENV NODE_ENV=production \
    NEXT_TELEMETRY_DISABLED=1 \
    PORT=3000
RUN addgroup -S shoppilot && adduser -S shoppilot -G shoppilot
COPY --from=builder --chown=shoppilot:shoppilot /srv/app/.next/standalone ./
COPY --from=builder --chown=shoppilot:shoppilot /srv/app/.next/static ./.next/static
COPY --from=builder --chown=shoppilot:shoppilot /srv/app/public ./public
USER shoppilot

EXPOSE 3000

CMD ["node", "server.js"]
