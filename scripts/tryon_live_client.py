"""Measure tryon_gpu from here: cold start, then a streamed session (webcam-modal-live.md, phase 2).

    python scripts/tryon_live_client.py health  --url https://...modal.run
    python scripts/tryon_live_client.py stream  --url https://...modal.run --video clip.mp4 \
        --garment garment.png --seconds 20 --out out/live

The service key comes from TRYON_GPU_SERVICE_KEY. `stream` plays the video at --fps as a webcam
would (letterboxed onto 832x480), and pairs output frame k with input frame k: the server answers
every input frame, in order, chunk by chunk. Prints one JSON summary.
"""

from __future__ import annotations

import argparse
import asyncio
import io
import json
import os
import statistics
import time
from pathlib import Path

import av
import httpx
import websockets
from PIL import Image

WIDTH, HEIGHT = 832, 480


def letterbox(frame: Image.Image) -> Image.Image:
    scale = min(WIDTH / frame.width, HEIGHT / frame.height)
    size = (round(frame.width * scale), round(frame.height * scale))
    canvas = Image.new("RGB", (WIDTH, HEIGHT), (128, 128, 128))
    canvas.paste(frame.convert("RGB").resize(size, Image.LANCZOS),
                 ((WIDTH - size[0]) // 2, (HEIGHT - size[1]) // 2))
    return canvas


def load_frames(video: Path, limit: int) -> list[bytes]:
    frames = []
    with av.open(str(video)) as container:
        for frame in container.decode(video=0):
            out = io.BytesIO()
            letterbox(frame.to_image()).save(out, format="JPEG", quality=80)
            frames.append(out.getvalue())
            if len(frames) >= limit:
                break
    return frames


def health(args: argparse.Namespace) -> None:
    """Time a /health call; on a cold app it waits for the container and the model load."""
    started = time.perf_counter()
    response = httpx.get(f"{args.url}/health", timeout=600)
    print(json.dumps({"health": response.json(), "status": response.status_code,
                      "seconds": round(time.perf_counter() - started, 2)}))


def percentile(values: list[float], q: float) -> float:
    ordered = sorted(values)
    return ordered[min(len(ordered) - 1, round(q * (len(ordered) - 1)))]


async def stream(args: argparse.Namespace, inputs: list[bytes], garment: bytes) -> None:
    headers = {"X-Service-Key": os.environ["TRYON_GPU_SERVICE_KEY"]}

    async with httpx.AsyncClient(base_url=args.url, timeout=600) as client:
        started = time.perf_counter()
        response = await client.post(
            "/v1/sessions", headers=headers,
            files={"garment": ("garment.png", garment, "image/png")},
            data={"category": args.category, "max_seconds": str(args.max_seconds)})
        open_seconds = time.perf_counter() - started
        response.raise_for_status()
        session = response.json()

        sent: list[float] = []
        received: list[tuple[float, bytes]] = []
        ended: dict = {}
        async with websockets.connect(session["ws_url"], max_size=8 * 1024 * 1024) as ws:
            connected = time.perf_counter()

            async def send() -> None:
                period = 1.0 / args.fps
                for i, frame in enumerate(inputs):
                    delay = connected + i * period - time.perf_counter()
                    if delay > 0:
                        await asyncio.sleep(delay)
                    sent.append(time.perf_counter())
                    await ws.send(frame)
                await ws.send(json.dumps({"type": "end"}))

            async def receive() -> None:
                async for message in ws:
                    if isinstance(message, bytes):
                        received.append((time.perf_counter(), message))
                    else:
                        ended.update(json.loads(message))

            sender = asyncio.create_task(send())
            with_timeout = asyncio.wait_for(receive(), args.seconds + 120)
            try:
                await with_timeout
            finally:
                sender.cancel()
        usage = (await client.get(f"/v1/sessions/{session['id']}", headers=headers)).json()

    latencies = [recv - sent[k] for k, (recv, _) in enumerate(received) if k < len(sent)]
    first_out = received[0][0] - sent[0] if received else None
    steady = [t for t, _ in received[len(received) // 4:]]
    out_fps = (len(steady) - 1) / (steady[-1] - steady[0]) if len(steady) > 1 else None
    summary = {
        "open_seconds": round(open_seconds, 2),
        "frames_sent": len(sent),
        "frames_received": len(received),
        "first_output_seconds": round(first_out, 2) if first_out else None,
        "output_fps_steady": round(out_fps, 2) if out_fps else None,
        "latency_p50": round(statistics.median(latencies), 3) if latencies else None,
        "latency_p90": round(percentile(latencies, 0.9), 3) if latencies else None,
        "upload_kbps": round(sum(map(len, inputs)) * 8 / 1000 / args.seconds),
        "ended": ended,
        "server_used_seconds": usage.get("used_seconds"),
    }
    if args.out and received:
        save_video(Path(args.out), [m for _, m in received], args.fps)
        summary["video"] = str(Path(args.out) / "output.mp4")
    print(json.dumps(summary))


def save_video(out: Path, frames: list[bytes], fps: float) -> None:
    out.mkdir(parents=True, exist_ok=True)
    with av.open(str(out / "output.mp4"), "w") as container:
        first = Image.open(io.BytesIO(frames[0]))
        video = container.add_stream("libx264", rate=round(fps))
        codec = video.codec_context
        codec.width, codec.height, codec.pix_fmt = first.width, first.height, "yuv420p"
        for jpeg in frames:
            image = Image.open(io.BytesIO(jpeg)).convert("RGB")
            for packet in video.encode(av.VideoFrame.from_image(image)):
                container.mux(packet)
        for packet in video.encode():
            container.mux(packet)


def main() -> None:
    parser = argparse.ArgumentParser()
    sub = parser.add_subparsers(dest="command", required=True)
    h = sub.add_parser("health")
    h.add_argument("--url", required=True)
    s = sub.add_parser("stream")
    s.add_argument("--url", required=True)
    s.add_argument("--video", required=True)
    s.add_argument("--garment", required=True)
    s.add_argument("--category", default="tops")
    s.add_argument("--seconds", type=float, default=20)
    s.add_argument("--max-seconds", type=int, default=30)
    s.add_argument("--fps", type=float, default=24)
    s.add_argument("--out", default="")
    args = parser.parse_args()
    if args.command == "health":
        health(args)
    else:
        source = load_frames(Path(args.video), 10_000)
        inputs = [source[i % len(source)] for i in range(int(args.seconds * args.fps))]
        asyncio.run(stream(args, inputs, Path(args.garment).read_bytes()))


if __name__ == "__main__":
    main()
