# Shared by every location that forwards to Django.
proxy_pass http://ndr_api;
proxy_set_header Host $host;
proxy_set_header X-Real-IP $remote_addr;   # the real client IP, for rate limits
proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
proxy_set_header X-Forwarded-Proto $scheme;
# An eval-hook reply waits for the TMS write (retries + backoff) and maybe the LLM.
proxy_read_timeout 120s;
