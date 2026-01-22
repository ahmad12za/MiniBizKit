from PIL import Image, ImageDraw, ImageFont

def make_icon(size, name):
    img = Image.new("RGB", (size, size), "#0b1220")
    draw = ImageDraw.Draw(img)

    # إطار
    draw.rounded_rectangle(
        (12, 12, size-12, size-12),
        radius=size//6,
        outline="#2e7dff",
        width=size//30
    )

    text = "MB"
    font_size = size // 2

    try:
        font = ImageFont.truetype("DejaVuSans-Bold.ttf", font_size)
    except:
        font = ImageFont.load_default()

    # الطريقة الجديدة الصحيحة
    bbox = draw.textbbox((0, 0), text, font=font)
    text_w = bbox[2] - bbox[0]
    text_h = bbox[3] - bbox[1]

    draw.text(
        ((size - text_w)//2, (size - text_h)//2),
        text,
        fill="#2e7dff",
        font=font
    )

    img.save(name)
    print("created:", name)

make_icon(192, "static/icon-192.png")
make_icon(512, "static/icon-512.png")
