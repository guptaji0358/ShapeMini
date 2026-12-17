# Kaggle job: image -> textured GLB with Hunyuan3D-2 shape generation + Hunyuan3D-Paint (GPU, 16 GB).
# Output: /kaggle/working/output.glb. If only the texture stage fails, output.glb is the untextured
# shape and /kaggle/working/texture_error.txt says why, so the GPU time is not wasted.
import base64, gc, json, os, shutil, struct, subprocess, sys, time, traceback

# Outside /kaggle/working, so the clone is not saved as kernel output.
REPO = "/tmp/Hunyuan3D-2"
OUT = "/kaggle/working/output.glb"
SHAPE = "/tmp/shape.glb"
TEXTURE_ERROR = "/kaggle/working/texture_error.txt"
MAX_FACES = 40000  # UV unwrapping and baking are CPU-bound and scale badly with face count
RUN_ID = ""  # replaced per run by studio_agent/kaggle_backend.py
TEST_IMAGE_B64 = ""  # replaced per run by studio_agent/kaggle_backend.py


def run(cmd, cwd=None, env=None):
    print("+", " ".join(cmd), flush=True)
    subprocess.run(cmd, cwd=cwd, env=env, check=True)


def glb_json(path):
    with open(path, "rb") as fh:
        data = fh.read()
    if data[:4] != b"glTF" or len(data) < 1024:
        raise ValueError(f"{path} is not a valid GLB ({len(data)} bytes)")
    (length,) = struct.unpack_from("<I", data, 12)
    return json.loads(data[20:20 + length])


def build_extensions():
    """Compile the two native modules Hunyuan3D-Paint needs, in place."""
    texgen = os.path.join(REPO, "hy3dgen", "texgen")
    env = dict(os.environ, TORCH_CUDA_ARCH_LIST="7.5", MAX_JOBS="4")  # 7.5 = Tesla T4
    raster = os.path.join(texgen, "custom_rasterizer")
    run([sys.executable, "setup.py", "build_ext", "--inplace"], cwd=raster, env=env)
    sys.path.insert(0, raster)
    run([sys.executable, "setup.py", "build_ext", "--inplace"],
        cwd=os.path.join(texgen, "differentiable_renderer"), env=env)


def allow_local_pipeline_code():
    """Newer diffusers refuses the repo's own hunyuanpaint/pipeline.py without trust_remote_code."""
    path = os.path.join(REPO, "hy3dgen", "texgen", "utils", "multiview_utils.py")
    with open(path) as fh:
        source = fh.read()
    if "trust_remote_code" in source:
        return
    old = "custom_pipeline=custom_pipeline_path,"
    if source.count(old) != 1:
        raise ValueError(f"cannot add trust_remote_code: {path} has changed upstream")
    with open(path, "w") as fh:
        fh.write(source.replace(old, old + " trust_remote_code=True,"))


def texture(mesh, image):
    import torch
    import trimesh
    build_extensions()
    allow_local_pipeline_code()
    from hy3dgen.texgen import Hunyuan3DPaintPipeline

    pipeline = Hunyuan3DPaintPipeline.from_pretrained("tencent/Hunyuan3D-2")
    pipeline.enable_model_cpu_offload()
    textured = pipeline(mesh, image=image)

    visual = textured.visual
    material = visual.material
    picture = getattr(material, "baseColorTexture", None) or getattr(material, "image", None)
    if picture is None or getattr(visual, "uv", None) is None:
        raise ValueError("the paint pipeline returned a mesh without UVs or a texture image")
    # Explicit non-metallic material: glTF's default metallicFactor is 1, which renders dark.
    visual.material = trimesh.visual.material.PBRMaterial(
        baseColorTexture=picture.convert("RGB"), metallicFactor=0.0, roughnessFactor=0.8)
    textured.export(OUT)
    doc = glb_json(OUT)
    if not doc.get("images") or not doc.get("materials"):
        raise ValueError("the exported GLB has no material image")
    print(f"texture ok: size={picture.size}, peak VRAM {torch.cuda.max_memory_allocated() / 2**30:.1f} GiB",
          flush=True)


def main():
    t0 = time.time()
    with open("/kaggle/working/run_id.txt", "w") as fh:
        fh.write(RUN_ID)
    if not os.path.isdir(REPO):
        run(["git", "clone", "--depth", "1", "https://github.com/Tencent-Hunyuan/Hunyuan3D-2.git", REPO])
    run([sys.executable, "-m", "pip", "install", "-q", "-r", "requirements.txt", "transformers>=4.48,<5"], cwd=REPO)
    run([sys.executable, "-m", "pip", "install", "-q", "-e", "."], cwd=REPO)
    sys.path.insert(0, REPO)

    import torch
    from PIL import Image
    from hy3dgen.shapegen import (DegenerateFaceRemover, FaceReducer, FloaterRemover,
                                  Hunyuan3DDiTFlowMatchingPipeline)

    image_path = "/tmp/input.png"
    with open(image_path, "wb") as fh:
        fh.write(base64.b64decode(TEST_IMAGE_B64))
    image = Image.open(image_path).convert("RGBA")
    if image.getextrema()[3][0] == 255:  # fully opaque: cut the subject out of its background
        from hy3dgen.rembg import BackgroundRemover
        image = BackgroundRemover()(image.convert("RGB"))

    pipeline = Hunyuan3DDiTFlowMatchingPipeline.from_pretrained("tencent/Hunyuan3D-2")
    mesh = pipeline(image=image)[0]
    print(f"shape: faces={len(mesh.faces)}, seconds={round(time.time() - t0, 1)}", flush=True)
    for step in (FloaterRemover(), DegenerateFaceRemover()):
        mesh = step(mesh)
    mesh = FaceReducer()(mesh, max_facenum=MAX_FACES)
    mesh.export(SHAPE)
    glb_json(SHAPE)

    # The shape model and the paint models do not have to be in GPU memory at the same time.
    del pipeline
    gc.collect()
    torch.cuda.empty_cache()
    torch.cuda.reset_peak_memory_stats()

    faces = len(mesh.faces)
    try:
        texture(mesh, image)
    except Exception:
        report = traceback.format_exc()
        print(report, flush=True)
        with open(TEXTURE_ERROR, "w") as fh:
            fh.write(report[-4000:])
        shutil.copyfile(SHAPE, OUT)
    print(f"OK output.glb {os.path.getsize(OUT)} bytes, faces={faces}, seconds={round(time.time() - t0, 1)}",
          flush=True)


if __name__ == "__main__":
    main()
