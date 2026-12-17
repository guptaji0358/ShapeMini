# Kaggle job: image -> untextured GLB with Hunyuan3D-2 shape generation (GPU).
# Output: /kaggle/working/output.glb (checked before the run ends).
import base64, glob, io, os, subprocess, sys, time

# Outside /kaggle/working, so the clone is not saved as kernel output.
REPO = "/tmp/Hunyuan3D-2"
OUT = "/kaggle/working/output.glb"
RUN_ID = ""  # replaced per run by studio_agent/kaggle_backend.py
TEST_IMAGE_B64 = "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iBIAgCgBAIgSAIAoAQCIEgCAKAEAiBIAgCgBAIgSAIAoAQCIEgCAKAEAiBIAgCgBAIh6ejweq58BgAXcAACiBAAgSgAAogQAIEoAAKIEACBKAACiBAAgSgAAogQAIEoAAKIEACBKAACiBAAgSgAAogQAIEoAAKIEACBKAACiBAAgSgAAogQAIEoAAKIEACBKAACiBAAgSgAAogQAIEoAAKIEACBKAACiBAAgSgAAogQAIEoAAKIEACBKAACiBAAgSgAAogQAIEoAAKIEACBKAACiBAAgSgAAogQAIEoAAKIEACBKAACiBAAgSgAAogQAIEoAAKIEACBKAACiBAAgSgAAogQAIEoAAKIEACBKAACiBAAgSgAAogQAIEoAAKIEACBKAACiBAAgSgAAogQAIEoAAKIEACBKAACiBAAgSgAAogQAIEoAAKIEACBKAACiBAAgSgAAogQAIEoAAKIEACBKAACiBAAgSgAAogQAIEoAAKIEACBKAACiBAAgSgAAogQAIEoAAKIEACBKAACiBAAgSgAAogQAIEoAAKIEACBKAACiBAAgSgAAogQAIEoAAKIEACBKAACiBAAgSgAAogQAIEoAAKIEACBKAACiBAAgSgAAogQAIEoAAKIEACBKAACiBAAgSgAAogQAIEoAAKIEACBKAACiBAAgSgAAogQAIEoAAKIEACBKAACiBAAgSgAAogQAIEoAAKIEAOBN07/wvyBJyf/atwAAAABJRU5ErkJggg=="  # used only when no input image is attached

def run(cmd, cwd=None):
    print("+", " ".join(cmd), flush=True)
    subprocess.run(cmd, cwd=cwd, check=True)

def find_input_image():
    for pattern in ("/kaggle/input/**/*.png", "/kaggle/input/**/*.jpg", "/kaggle/input/**/*.jpeg"):
        hits = sorted(glob.glob(pattern, recursive=True))
        if hits:
            return hits[0]
    path = "/tmp/input.png"
    with open(path, "wb") as fh:
        fh.write(base64.b64decode(TEST_IMAGE_B64))
    return path

def main():
    t0 = time.time()
    with open("/kaggle/working/run_id.txt", "w") as fh:
        fh.write(RUN_ID)
    if not os.path.isdir(REPO):
        run(["git", "clone", "--depth", "1", "https://github.com/Tencent-Hunyuan/Hunyuan3D-2.git", REPO])
    run([sys.executable, "-m", "pip", "install", "-q", "-r", "requirements.txt", "transformers>=4.48,<5"], cwd=REPO)
    run([sys.executable, "-m", "pip", "install", "-q", "-e", "."], cwd=REPO)
    sys.path.insert(0, REPO)

    from PIL import Image
    from hy3dgen.shapegen import Hunyuan3DDiTFlowMatchingPipeline

    image_path = find_input_image()
    print("input image:", image_path, flush=True)
    pipeline = Hunyuan3DDiTFlowMatchingPipeline.from_pretrained("tencent/Hunyuan3D-2")
    image = Image.open(image_path).convert("RGBA")
    if image.getextrema()[3][0] == 255:  # fully opaque: cut the subject out of its background
        from hy3dgen.rembg import BackgroundRemover
        image = BackgroundRemover()(image.convert("RGB"))
    mesh = pipeline(image=image)[0]
    mesh.export(OUT)

    size = os.path.getsize(OUT)
    with open(OUT, "rb") as fh:
        magic = fh.read(4)
    if magic != b"glTF" or size < 1024:
        raise SystemExit(f"output is not a valid GLB ({size} bytes, magic {magic!r})")
    print(f"OK output.glb {size} bytes, faces={len(mesh.faces)}, seconds={round(time.time()-t0,1)}", flush=True)

if __name__ == "__main__":
    main()
