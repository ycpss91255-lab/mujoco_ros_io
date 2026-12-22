import base64
import json
import sys
from pathlib import Path

from playwright.sync_api import sync_playwright

url, directory = sys.argv[1:]
output = Path(directory)
with sync_playwright() as playwright:
    browser = playwright.chromium.launch(args=[
        "--ozone-platform=headless", "--use-gl=angle", "--use-angle=gl-egl",
        "--enable-gpu", "--disable-software-rasterizer",
    ])
    gpu = browser.new_browser_cdp_session().send("SystemInfo.getInfo")["gpu"]
    (output / "browser-gpu.json").write_text(json.dumps(gpu, indent=2) + "\n")
    renderer = gpu.get("auxAttributes", {}).get("glRenderer", "")
    assert renderer and not any(name in renderer.lower() for name in ("swiftshader", "llvmpipe", "software")), (
        f"Chromium could not start hardware rendering: {renderer!r}")
    page = browser.new_page(viewport={"width": 320, "height": 240})
    page.expose_function("recordingStarted", lambda: (output / "camera-ready").touch())
    page.add_init_script("""(() => {
      const original = HTMLCanvasElement.prototype.getContext;
      HTMLCanvasElement.prototype.getContext = function(kind, attributes) {
        if (kind === 'webgl' || kind === 'webgl2' || kind === 'experimental-webgl')
          attributes = {...attributes, preserveDrawingBuffer: true};
        return original.call(this, kind, attributes);
      };
    })()""")
    page.goto(url)
    page.locator('[data-status="scene-ready"]').wait_for(state="attached", timeout=30_000)
    canvas = page.locator("canvas").first
    canvas.wait_for(state="visible")
    result = canvas.evaluate("""canvas => new Promise((resolve, reject) => {
      const frames = [];
      const chunks = [];
      const scratch = document.createElement('canvas');
      scratch.width = canvas.width;
      scratch.height = canvas.height;
      const context = scratch.getContext('2d', {willReadFrequently: true});
      const stream = canvas.captureStream(0);
      const [track] = stream.getVideoTracks();
      const recorder = new MediaRecorder(stream, {mimeType: 'video/webm;codecs=vp8'});
      recorder.ondataavailable = event => chunks.push(event.data);
      recorder.onerror = reject;
      recorder.onstop = () => {
        const reader = new FileReader();
        reader.onerror = reject;
        reader.onload = () => resolve({frames, data: reader.result.split(',')[1]});
        reader.readAsDataURL(new Blob(chunks, {type: 'video/webm'}));
      };
      let start;
      function sample(timestamp) {
        if (start === undefined) {
          start = timestamp;
          recordingStarted();
        }
        track.requestFrame();
        context.drawImage(canvas, 0, 0);
        const rgba = context.getImageData(0, 0, scratch.width, scratch.height).data;
        const pixels = new Uint32Array(rgba.buffer);
        let hash = 2166136261;
        for (let i = 0; i < pixels.length; i += 1)
          hash = Math.imul(hash ^ pixels[i], 16777619);
        frames.push([timestamp - start, (hash >>> 0).toString(16),
                     performance.timeOrigin + timestamp]);
        if (timestamp - start < 14000) requestAnimationFrame(sample);
        else recorder.stop();
      }
      recorder.start();
      requestAnimationFrame(sample);
    })""")
    (output / "warehouse.webm").write_bytes(base64.b64decode(result["data"]))
    (output / "source-frames.json").write_text(json.dumps(result["frames"]) + "\n")
