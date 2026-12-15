#!/bin/sh
# Start a virtual display and run uvicorn headful under it.
# Workday's Akamai WAF rejects headless Chromium (HTTP 406/429); headful passes.
rm -f /tmp/.X99-lock /tmp/.X11-unix/X99

Xvfb :99 -screen 0 1280x1024x24 -nolisten tcp &
XVFB_PID=$!
sleep 2

if ! kill -0 "$XVFB_PID" 2>/dev/null; then
    echo "Xvfb failed to start; falling back to headless" >&2
    unset DISPLAY
    exec uvicorn app.main:app --host 0.0.0.0 --port 8000
fi

export DISPLAY=:99
exec uvicorn app.main:app --host 0.0.0.0 --port 8000
