# ---------------------------------------------------------------------------
# Chat widget — static build served by nginx (multi-stage, non-root)
# ---------------------------------------------------------------------------
FROM node:24-alpine AS builder
WORKDIR /srv/app
COPY frontend/chat-widget/package.json frontend/chat-widget/package-lock.json* ./
RUN npm ci --legacy-peer-deps || npm install --legacy-peer-deps
COPY frontend/chat-widget ./
RUN npm run build

FROM nginx:1.27-alpine AS runtime
RUN apk update && apk upgrade --no-cache
COPY --from=builder /srv/app/dist /usr/share/nginx/html
COPY --from=builder /srv/app/index.html /usr/share/nginx/html/index.html
RUN printf 'server {\n\
    listen 80;\n\
    server_name _;\n\
    root /usr/share/nginx/html;\n\
    add_header Access-Control-Allow-Origin "*" always;\n\
    add_header X-Content-Type-Options nosniff always;\n\
    location /widget.js {\n\
        add_header Access-Control-Allow-Origin "*" always;\n\
        add_header Cache-Control "public, max-age=3600" always;\n\
    }\n\
    location / {\n\
        try_files /index.html =404;\n\
    }\n\
}\n' > /etc/nginx/conf.d/default.conf
EXPOSE 80
HEALTHCHECK --interval=30s --timeout=3s --retries=3 CMD wget -qO- http://127.0.0.1/widget.js >/dev/null || exit 1
