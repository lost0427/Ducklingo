# Ducklingo

## Run

```console
$ conda activate ducklingo
$ python serve.py                # http://127.0.0.1:8000
$ python serve.py --port 8080
$ python serve.py --reload       # backend hot reload (Windows: local transcription unavailable)
```

Stop with Ctrl+C.

## Configuration

`config/config.toml` is created from `config/config.example.toml` on first run and is not tracked by git. Edit it locally.

Outbound provider and video URLs are limited to a literal allowlist in `[network]`. Domain entries also match subdomains; IP entries must include a port (`ip:port`). Nothing is DNS-resolved, so the check works with fake-ip or a TUN resolver. Leaving out the `[network]` section blocks every provider and video URL.

```toml
[network]
provider_hosts = ["api.openai.com", "127.0.0.1:11434"]
video_hosts = ["youtube.com", "bilibili.com"]
```

