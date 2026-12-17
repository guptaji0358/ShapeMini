# Kaggle job: text prompt -> GLB on a T4.
# Stage 1 draws a reference picture with SDXL (in its own process, so its GPU memory is released).
# Stage 2 runs one of the existing Hunyuan3D-2 image kernels on that picture, unchanged.
# Outputs: /kaggle/working/output.glb (from stage 2) and /kaggle/working/reference.png.
import base64, os, re, subprocess, sys

RUN_ID = ""  # replaced per run by studio_agent/text_to_3d.py
PROMPT_B64 = ""  # replaced per run: the user's prompt, UTF-8
IMAGE_KERNEL_B64 = ""  # replaced per run: source of hunyuan3d_textured.py or hunyuan3d_shape.py

REFERENCE = "/kaggle/working/reference.png"
DRAW = r'''
import sys, torch
from diffusers import AutoencoderKL, StableDiffusionXLPipeline
prompt, out = sys.argv[1], sys.argv[2]
vae = AutoencoderKL.from_pretrained("madebyollin/sdxl-vae-fp16-fix", torch_dtype=torch.float16)
pipe = StableDiffusionXLPipeline.from_pretrained(
    "stabilityai/stable-diffusion-xl-base-1.0", vae=vae, torch_dtype=torch.float16,
    variant="fp16", use_safetensors=True)
pipe.enable_model_cpu_offload()
image = pipe(
    prompt="a single " + prompt,
    prompt_2="one object, whole object in frame, centered, three-quarter view, "
             "isolated on a plain white background, 3D render, even studio lighting",
    negative_prompt="multiple objects, cropped, cut off, text, watermark, scenery, floor, shadow, blurry",
    num_inference_steps=30, guidance_scale=7.0, height=1024, width=1024,
    generator=torch.Generator("cpu").manual_seed(1234)).images[0]
image.resize((768, 768)).save(out)
'''


def main():
    with open("/kaggle/working/run_id.txt", "w") as fh:
        fh.write(RUN_ID)
    prompt = base64.b64decode(PROMPT_B64).decode("utf-8")
    subprocess.run([sys.executable, "-m", "pip", "install", "-q", "diffusers>=0.31,<0.36",
                    "transformers>=4.48,<5", "accelerate"], check=True)
    with open("/tmp/draw.py", "w") as fh:
        fh.write(DRAW)
    subprocess.run([sys.executable, "/tmp/draw.py", prompt, REFERENCE], check=True)
    print(f"reference.png {os.path.getsize(REFERENCE)} bytes", flush=True)

    with open(REFERENCE, "rb") as fh:
        picture = base64.b64encode(fh.read()).decode("ascii")
    stage = base64.b64decode(IMAGE_KERNEL_B64).decode("utf-8")
    stage, n_image = re.subn(r'^TEST_IMAGE_B64 = "[^"]*"',
                             lambda _: f'TEST_IMAGE_B64 = "{picture}"', stage, flags=re.M)
    stage, n_id = re.subn(r'^RUN_ID = "[^"]*"', lambda _: f'RUN_ID = "{RUN_ID}"', stage, flags=re.M)
    if n_image != 1 or n_id != 1:
        raise SystemExit("the image kernel is missing its TEST_IMAGE_B64 or RUN_ID line")
    with open("/tmp/image_stage.py", "w") as fh:
        fh.write(stage)
    subprocess.run([sys.executable, "/tmp/image_stage.py"], check=True)


if __name__ == "__main__":
    main()
