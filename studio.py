"""Local short-video editor. Run with python3 studio.py."""
import argparse
import cgi
import json
import math
import os
from pathlib import Path
import re
import secrets
import shutil
import subprocess
import tempfile
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse
from urllib.request import Request, urlopen

ROOT = Path(__file__).resolve().parent
FF = os.environ.get("FFMPEG") or shutil.which("ffmpeg") or str(ROOT / ".runtime" / "ffmpeg")
POOL = threading.BoundedSemaphore(1)
JOBS = {}
STORE = None


def ff(args, cwd=None, check=True):
    result = subprocess.run([FF, "-nostdin", "-hide_banner", *args], cwd=cwd,
                            stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, timeout=3600)
    log = result.stderr.decode(errors="replace")
    if check and result.returncode:
        raise ValueError("영상을 처리하지 못했습니다. 재생 가능한 MP4 또는 MOV 파일을 확인해 주세요.")
    return log


def media(path):
    log = ff(["-protocol_whitelist", "file,pipe", "-i", str(path)], check=False)
    match = re.search(r"Duration: (\d+):(\d+):([\d.]+)", log)
    if not match or "Video:" not in log:
        raise ValueError("재생 시간을 읽을 수 있는 영상 파일이 필요합니다.")
    h, m, s = map(float, match.groups())
    duration = h * 3600 + m * 60 + s
    if duration <= 0:
        raise ValueError("영상 길이를 확인해 주세요.")
    return duration


def clock(t):
    cs = round(t * 100)
    return f"{cs//360000}:{cs//6000%60:02}:{cs//100%60:02}.{cs%100:02}"


def read_srt(path):
    entries = []
    for block in re.split(r"\n\s*\n", path.read_text(encoding="utf-8-sig").replace("\r", "").strip()):
        times = re.search(r"(\d+):(\d+):(\d+)[,.](\d{3}) --> (\d+):(\d+):(\d+)[,.](\d{3})[^\n]*\n(.+)", block, re.S)
        if times:
            nums = list(map(int, times.groups()[:8]))
            def seconds(i):
                h, m, s, ms = nums[i:i+4]
                return h * 3600 + m * 60 + s + ms / 1000
            line = re.sub(r"<[^>]+>|[{}\\]", "", times[9]).replace("\n", " ")
            entries.append((seconds(0), seconds(4), line))
    if not entries:
        raise ValueError("자막을 읽지 못했습니다. UTF-8 SRT 형식을 확인해 주세요.")
    return entries


def captions(path, start, length, beat, lines, index, reaction):
    font = "Apple SD Gothic Neo" if os.sys.platform == "darwin" else "Noto Sans CJK KR"
    header = f"""[Script Info]
ScriptType: v4.00+
PlayResX: 720
PlayResY: 1280
WrapStyle: 0
[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Main,{font},54,&H00FFFFFF,&H00FFFFFF,&H00171724,&H00171724,-1,0,0,0,100,100,0,0,1,4,1,2,44,44,184,1
[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""
    events = []
    def event(a, b, body, layer=0):
        if b > a:
            events.append(f"Dialogue: {layer},{clock(a)},{clock(b)},Main,,0,0,0,,{body}\n")
    hooks = ["여기, 잠깐!", "이 장면 주목", "눈 깜빡이면 지나갑니다"]
    event(0, min(length, 1.6), r"{\an8\pos(360,146)\c&H90F9FF&\fad(90,140)}" + hooks[index % 3])
    for a, b, line in lines:
        event(max(0, a-start), min(length, b-start), line)
    if reaction:
        # An original animated cutaway: a little cameraman pops into frame.
        b = min(length, beat + 1.5)
        event(beat, b, r"{\an7\move(64,440,64,390,0,180)\fad(0,100)\p1\bord5\c&H90F9FF&}m 0 16 l 82 16 90 0 126 0 136 16 196 16 196 118 0 118", 1)
        event(beat, b, r"{\an7\move(89,474,89,424,0,180)\fs46\bord0\c&H303030&}• ᴗ •", 2)
        quips = ["잠깐, 다시 봄!", "편집자도 멈칫", "줌인 각인데?"]
        event(beat, b, r"{\an7\move(64,575,64,525,0,180)\fs36\fad(0,100)}" + quips[index % 3], 2)
    path.write_text(header + "".join(events), encoding="utf-8")


def acquire(url, folder):
    if urlparse(url).scheme not in ("https", "http"):
        raise ValueError("http 또는 https 영상 주소를 입력해 주세요.")
    target = folder / "source"
    with urlopen(Request(url, headers={"User-Agent": "Mozilla/5.0"}), timeout=40) as response:
        if "html" not in response.headers.get("Content-Type", "").lower():
            with target.open("wb") as out:
                shutil.copyfileobj(response, out)
            return target
    if not shutil.which("yt-dlp"):
        raise ValueError("영상 페이지 링크에는 yt-dlp가 필요합니다. 직접 영상 URL이나 파일도 사용할 수 있습니다.")
    subprocess.run(["yt-dlp", "--no-playlist", "--no-progress", "-f", "best[ext=mp4]/best",
                    "-o", str(target), "--", url], check=True, timeout=1800, stdout=subprocess.DEVNULL)
    return target


def render(folder, job, url, count, reaction):
    try:
        source = acquire(url, folder) if url else folder / "source"
        duration = media(source)
        count = count or min(30, math.ceil(duration / 180))
        length = min(20, duration)
        job.update(status="장면 변화 분석 중", total=count)
        log = ff(["-protocol_whitelist", "file,pipe", "-i", str(source), "-an", "-vf",
                  "fps=2,scale=96:96,scdet=t=4", "-f", "null", "-"])
        scenes = [(float(t), float(score)) for score, t in re.findall(
            r"lavfi.scd.score: ([\d.]+), lavfi.scd.time: ([\d.]+)", log)]
        subtitles = folder / "source.srt"
        if not subtitles.exists() and shutil.which("whisper") and "Audio:" in ff(["-protocol_whitelist","file,pipe","-i",str(source)],check=False):
            job["status"] = "대사 자막 생성 중"
            ff(["-protocol_whitelist","file,pipe","-i",str(source),"-vn","-ac","1","-ar","16000","speech.wav"],folder)
            subprocess.run(["whisper", "speech.wav", "--model", "base", "--output_format", "srt",
                            "--fp16", "False"], cwd=folder, check=True, stdout=subprocess.DEVNULL, timeout=7200)
            subtitles = folder / "speech.srt"
        lines = read_srt(subtitles) if subtitles.exists() else []
        for i in range(count):
            job["status"] = f"{i+1}/{count}번째 쇼츠 편집 중"
            lo, hi = duration*i/count, duration*(i+1)/count
            peak, _ = max(((t,s) for t,s in scenes if lo <= t < hi),
                          key=lambda item:item[1], default=((lo+hi)/2, 0))
            start = min(max(0, peak-length*.45), duration-length)
            beat = min(length*.85, max(length*.15, peak-start))
            captions(folder/"edit.ass", start, length, beat, lines, i, reaction)
            name = f"short-{i+1:02}.mp4"
            graph = ("[0:v]fps=30,split[bg][fg];[bg]scale=180:320:force_original_aspect_ratio=increase,"
                     "crop=180:320,gblur=sigma=9,scale=720:1280[back];[fg]scale=720:1280:"
                     "force_original_aspect_ratio=decrease[front];[back][front]overlay=(W-w)/2:(H-h)/2,"
                     "setsar=1,ass=edit.ass[out]")
            extra = []
            if reaction and (folder/"reaction").exists():
                extra = ["-stream_loop","-1","-protocol_whitelist","file,pipe","-i","reaction"]
                graph = graph.replace("setsar=1,ass=edit.ass[out]", "setsar=1[base]")
                graph += (f";[1:v]fps=30,scale=720:1280:force_original_aspect_ratio=increase,"
                          f"crop=720:1280,setsar=1,trim=duration=1.5,setpts=PTS-STARTPTS+{beat}/TB[cut];"
                          f"[base][cut]overlay=eof_action=pass:enable='between(t,{beat},{beat+1.5})',ass=edit.ass[out]")
            ff(["-ss",str(start),"-protocol_whitelist","file,pipe","-i",str(source),*extra,"-t",str(length),
                "-filter_complex",graph,"-map","[out]","-map","0:a:0?","-c:v","libx264","-preset",
                "veryfast","-pix_fmt","yuv420p","-c:a","aac","-movflags","+faststart",name], folder)
            job["files"].append(name)
        job["status"] = "편집 완료"
    except Exception as exc:
        job["error"] = str(exc) if isinstance(exc, ValueError) else "영상이나 처리 도구를 불러오지 못했습니다. 파일 입력 및 설치 상태를 확인해 주세요."
    finally:
        job["done"] = True
        POOL.release()


class Handler(BaseHTTPRequestHandler):
    def reply(self, data, code=200):
        body = json.dumps(data).encode()
        self.send_response(code)
        self.send_header("Content-Type","application/json")
        self.send_header("Content-Length",str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        parts = self.path.strip("/").split("/")
        if self.path == "/":
            path = ROOT / "studio.html"
        elif len(parts) == 2 and parts[0] == "jobs" and parts[1] in JOBS:
            return self.reply(JOBS[parts[1]])
        elif len(parts) == 3 and parts[0] == "files" and parts[2] in JOBS.get(parts[1], {}).get("files", []):
            path = STORE / parts[1] / parts[2]
        else:
            return self.send_error(404)
        self.send_response(200)
        self.send_header("Content-Type","video/mp4" if path.suffix == ".mp4" else "text/html; charset=utf-8")
        self.send_header("Content-Length",str(path.stat().st_size))
        self.end_headers()
        with path.open("rb") as src:
            shutil.copyfileobj(src,self.wfile)

    def do_POST(self):
        port = self.server.server_port
        origins = [f"http://{host}:{port}" for host in ("localhost","127.0.0.1")]
        if os.environ.get("PUBLIC_ORIGIN"):
            origins = [os.environ["PUBLIC_ORIGIN"].rstrip("/")]
        if self.path != "/jobs" or self.headers.get("Origin") not in origins:
            return self.send_error(403)
        if not POOL.acquire(blocking=False):
            return self.reply({"error":"현재 편집을 마친 뒤 다시 시도해 주세요."},409)
        key = secrets.token_hex(12)
        folder = STORE / key
        try:
            form = cgi.FieldStorage(fp=self.rfile, headers=self.headers, environ={"REQUEST_METHOD":"POST"})
            count = int(form.getfirst("count","0"))
            if not 0 <= count <= 30:
                raise ValueError("생성 수는 1~30개에서 선택해 주세요.")
            url = form.getfirst("url","").strip()
            folder.mkdir()
            if not url and ("video" not in form or not form["video"].filename):
                raise ValueError("원본 영상을 선택해 주세요.")
            for field, filename in [("video","source"),("srt","source.srt"),("cutaway","reaction")]:
                if field in form and form[field].filename:
                    with (folder/filename).open("wb") as out:
                        shutil.copyfileobj(form[field].file,out)
            job = JOBS[key] = dict(status="원본 확인 중", files=[], done=False)
            threading.Thread(target=render,args=(folder,job,url,count,form.getfirst("reaction")=="on"),daemon=True).start()
        except Exception as exc:
            POOL.release()
            return self.reply({"error":str(exc)},400)
        self.reply({"id":key},202)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--port",type=int,default=8766)
    parser.add_argument("--open", action="store_true")
    args = parser.parse_args()
    if not shutil.which(FF):
        parser.exit(1,"FFmpeg가 필요합니다. README.md의 실행 방법을 확인해 주세요.\n")
    with tempfile.TemporaryDirectory(prefix="short-studio-") as tmp:
        STORE = Path(tmp)
        with ThreadingHTTPServer((os.environ.get("BIND_HOST", "127.0.0.1"),args.port), Handler) as server:
            address = f"http://127.0.0.1:{server.server_port}"
            print(address, flush=True)
            if args.open:
                import webbrowser
                webbrowser.open(address)
            try:
                server.serve_forever()
            except KeyboardInterrupt:
                pass
