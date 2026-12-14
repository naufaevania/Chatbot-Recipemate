import glob
from PIL import Image

for f in glob.glob("backend/data/images/*.jpg"):
    im = Image.open(f).convert("RGB")
    im.thumbnail((800, 800))
    im.save(f, "JPEG", quality=75, optimize=True)