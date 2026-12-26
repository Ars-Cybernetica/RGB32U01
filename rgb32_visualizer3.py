import hashlib
import struct
import tkinter as tk
from tkinter import filedialog, messagebox
import zlib

# Исходный текст по умолчанию (сразу и кириллица, и латиница, и цифры)
DEFAULT_TEXT = "Привет, GitHub! RGB32U01 [2026] +1 = OK"

# --- Универсальный двуязычный словарь (6 бит = 0..63) ---
RU_LETTERS = "абвгдеёжзийклмнопрстуфхцчшщъыьэюя"  # 33 буквы
EN_LETTERS = "abcdefghijklmnopqrstuvwxyz"         # 26 букв

# Базовая таблица (коды 0..61) + два служебных префикса (62 и 63)
BASE_CHARS = [" "] + list(RU_LETTERS) + list(EN_LETTERS) + [".", ","]
assert len(BASE_CHARS) == 62

SHIFT_UPPER = 62  # Следующий символ в верхнем регистре
SHIFT_EXT = 63    # Следующий символ из расширенного набора EXT_CHARS

# Расширенная таблица (включает [ ] - + = и другие спецсимволы, до 64 штук)
EXT_CHARS = (
    "0123456789"
    "!?-—–«»\"':;()№\n"
    "@/_#$%&*+=<>[]{}|\\~^"
)
assert len(EXT_CHARS) <= 64

ENC_BASE = {ch: i for i, ch in enumerate(BASE_CHARS)}
DEC_BASE = {i: ch for i, ch in enumerate(BASE_CHARS)}

ENC_EXT = {ch: i for i, ch in enumerate(EXT_CHARS)}
DEC_EXT = {i: ch for i, ch in enumerate(EXT_CHARS)}

# Палитра из 8 цветов (индексы 0..7)
PALETTE_HEX = [
    "#000000",  # 000 чёрный
    "#0000FF",  # 001 синий
    "#00FF00",  # 010 зелёный
    "#00FFFF",  # 011 циан
    "#FF0000",  # 100 красный
    "#FF00FF",  # 101 маджента
    "#FFFF00",  # 110 жёлтый
    "#FFFFFF",  # 111 белый
]

PALETTE_RGB = [
    (0, 0, 0),
    (0, 0, 255),
    (0, 255, 0),
    (0, 255, 255),
    (255, 0, 0),
    (255, 0, 255),
    (255, 255, 0),
    (255, 255, 255),
]

def position_key(j):
    digest = hashlib.sha256(b"RGB32-PERM-v1:" + j.to_bytes(2, "big")).digest()
    return digest, j

P = sorted(range(1024), key=position_key)

def normalize_text(text):
    """Заменяет редкие типографские символы на поддерживаемые аналоги."""
    replacements = {
        "…": "...",
        "„": "«",
        "“": "»",
        "”": "»",
        "’": "'",
        "\r\n": "\n",
        "\r": "\n",
        "\t": " ",
    }
    for old, new in replacements.items():
        text = text.replace(old, new)
    return text

def encode_text_to_grid(text):
    text = normalize_text(text)
    codes = []
    for ch in text:
        if ch in ENC_BASE:
            codes.append(ENC_BASE[ch])
        elif ch.isupper() and ch.lower() in ENC_BASE and ch.lower().isalpha():
            codes.extend([SHIFT_UPPER, ENC_BASE[ch.lower()]])
        elif ch in ENC_EXT:
            codes.extend([SHIFT_EXT, ENC_EXT[ch]])
        else:
            raise ValueError(f"Неподдерживаемый символ: {ch!r}")

    if len(codes) > 490:
        raise ValueError(
            f"Текст слишком длинный ({len(codes)} кодов, максимум 490). "
            f"Сократите текст примерно на {(len(codes) - 490) // 2 + 1} символов."
        )

    text_bits = "".join(f"{value:06b}" for value in codes)
    text_bits += "0" * ((-len(text_bits)) % 8)
    payload = bytes(int(text_bits[i:i + 8], 2) for i in range(0, len(text_bits), 8))

    header = struct.pack(
        ">8sHIH",
        b"RGB32U01",
        len(codes),
        zlib.crc32(payload) & 0xFFFFFFFF,
        0,
    )
    base_packet = header + payload

    padding = bytearray()
    counter = 0
    while len(padding) < 384 - len(base_packet):
        padding.extend(
            hashlib.sha256(
                b"RGB32-PAD-v1:" + base_packet + counter.to_bytes(4, "big")
            ).digest()
        )
        counter += 1

    packet = base_packet + bytes(padding[: 384 - len(base_packet)])
    bits = "".join(f"{byte:08b}" for byte in packet)
    logical = [int(bits[i:i + 3], 2) for i in range(0, len(bits), 3)]

    grid = [0] * 1024
    for i, color in enumerate(logical):
        grid[P[i]] = color

    return grid, len(codes)

def decode_grid(grid):
    logical = [grid[P[i]] for i in range(1024)]
    bits = "".join(f"{val:03b}" for val in logical)
    packet = bytes(int(bits[i:i + 8], 2) for i in range(0, 3072, 8))

    magic, num_codes, crc_expected, reserved = struct.unpack(">8sHIH", packet[:16])
    if magic != b"RGB32U01" or reserved != 0 or num_codes > 490:
        return None, 0

    payload_len = (num_codes * 6 + 7) // 8
    payload = packet[16 : 16 + payload_len]
    if (zlib.crc32(payload) & 0xFFFFFFFF) != crc_expected:
        return None, 0

    payload_bits = "".join(f"{b:08b}" for b in payload)
    codes = [int(payload_bits[i * 6 : (i + 1) * 6], 2) for i in range(num_codes)]

    out = []
    upper_next = False
    ext_next = False
    for code in codes:
        if ext_next:
            if code in DEC_EXT:
                out.append(DEC_EXT[code])
                ext_next = False
            else:
                return None, 0
        elif code == SHIFT_UPPER:
            if upper_next or ext_next:
                return None, 0
            upper_next = True
        elif code == SHIFT_EXT:
            if upper_next or ext_next:
                return None, 0
            ext_next = True
        elif code in DEC_BASE:
            ch = DEC_BASE[code]
            if upper_next:
                ch = ch.upper()
                upper_next = False
            out.append(ch)
        else:
            return None, 0

    if upper_next or ext_next:
        return None, 0

    return "".join(out), num_codes

def grid_to_png_bytes(grid, scale=10):
    """Собирает валидный PNG без сторонних библиотек."""
    size = 32 * scale
    raw_rows = bytearray()
    for r in range(32):
        row = bytearray([0])
        for c in range(32):
            rgb = bytes(PALETTE_RGB[grid[r * 32 + c]])
            row.extend(rgb * scale)
        for _ in range(scale):
            raw_rows.extend(row)

    def png_chunk(chunk_type, data):
        crc = zlib.crc32(chunk_type + data) & 0xFFFFFFFF
        return struct.pack(">I", len(data)) + chunk_type + data + struct.pack(">I", crc)

    ihdr = struct.pack(">IIBBBBB", size, size, 8, 2, 0, 0, 0)
    idat = zlib.compress(bytes(raw_rows), level=9)
    return (
        b"\x89PNG\r\n\x1a\n"
        + png_chunk(b"IHDR", ihdr)
        + png_chunk(b"IDAT", idat)
        + png_chunk(b"IEND", b"")
    )

def png_bytes_to_grid(data):
    """Читает PNG (сохранённый этой программой) и возвращает матрицу 32x32."""
    if not data.startswith(b"\x89PNG\r\n\x1a\n"):
        raise ValueError("Файл не является корректным PNG.")

    pos = 8
    width = height = None
    idat_chunks = bytearray()

    while pos < len(data):
        if pos + 8 > len(data):
            raise ValueError("Повреждённая структура PNG-файла.")
        length = struct.unpack(">I", data[pos : pos + 4])[0]
        chunk_type = data[pos + 4 : pos + 8]
        chunk_data = data[pos + 8 : pos + 8 + length]
        pos += 12 + length

        if chunk_type == b"IHDR":
            width, height, bit_depth, color_type, _, _, _ = struct.unpack(">IIBBBBB", chunk_data)
            if width != height or width % 32 != 0 or bit_depth != 8 or color_type != 2:
                raise ValueError("Неподдерживаемый формат PNG (нужен квадратный RGB 24-bit).")
        elif chunk_type == b"IDAT":
            idat_chunks.extend(chunk_data)
        elif chunk_type == b"IEND":
            break

    if width is None or not idat_chunks:
        raise ValueError("В PNG отсутствуют необходимые данные изображения.")

    scale = width // 32
    raw = zlib.decompress(bytes(idat_chunks))
    stride = 1 + width * 3
    rgb_to_idx = {rgb: i for i, rgb in enumerate(PALETTE_RGB)}

    grid = []
    for r in range(32):
        row_offset = (r * scale + scale // 2) * stride + 1
        for c in range(32):
            px_offset = row_offset + (c * scale + scale // 2) * 3
            rgb = (raw[px_offset], raw[px_offset + 1], raw[px_offset + 2])
            if rgb not in rgb_to_idx:
                raise ValueError(f"Неизвестный цвет пикселя {rgb} в ячейке ({r}, {c}).")
            grid.append(rgb_to_idx[rgb])

    return grid
# --- Графический интерфейс ---
def transform_grid(grid, rot, flip):
    res = list(grid)
    if flip:
        res = [res[r * 32 + (31 - c)] for r in range(32) for c in range(32)]
    for _ in range(rot):
        res = [res[r * 32 + c] for c in range(32) for r in range(31, -1, -1)]
    return res

def smart_decode(grid):
    """Проверяет все 8 ориентаций (4 поворота × 2 отражения)."""
    for flip in (False, True):
        for rot in range(4):
            candidate = transform_grid(grid, rot, flip)
            decoded, num_codes = decode_grid(candidate)
            if decoded is not None:
                return decoded, rot * 90, flip, num_codes
    return None, 0, False, 0

root = tk.Tk()
root.title("Визуализатор протокола RGB32U01 (RU + EN, 32×32)")
root.configure(bg="#1e1e1e")
root.resizable(False, False)

input_frame = tk.Frame(root, bg="#1e1e1e")
input_frame.pack(padx=20, pady=(15, 5), fill="x")

tk.Label(
    input_frame,
    text="Текст (RU + EN, цифры, перенос строки и спецсимволы):",
    fg="#dcdcdc", bg="#1e1e1e", font=("Consolas", 9)
).pack(anchor="w")

text_box = tk.Text(
    input_frame, height=4, width=56, font=("Consolas", 10),
    bg="#2d2d2d", fg="#ffffff", insertbackground="#ffffff",
    relief="flat", wrap="word", padx=6, pady=6
)
text_box.pack(fill="x", pady=(4, 8))
text_box.insert("1.0", DEFAULT_TEXT)

def paste_from_clipboard():
    try:
        clip_text = root.clipboard_get()
        text_box.delete("1.0", "end")
        text_box.insert("1.0", clip_text)
        on_generate()
    except tk.TclError:
        messagebox.showwarning("Буфер обмена", "В буфере обмена нет текста.")

def clear_text():
    text_box.delete("1.0", "end")

def handle_ctrl_shortcuts(event):
    if event.state & 0x4:
        if event.keycode == 86:
            paste_from_clipboard()
            return "break"
        elif event.keycode == 67:
            text_box.event_generate("<<Copy>>")
            return "break"
        elif event.keycode == 65:
            text_box.tag_add("sel", "1.0", "end")
            return "break"

text_box.bind("<KeyPress>", handle_ctrl_shortcuts)

btn_bar = tk.Frame(input_frame, bg="#1e1e1e")
btn_bar.pack(fill="x")

tk.Button(
    btn_bar, text="Вставить из буфера", command=paste_from_clipboard,
    bg="#3a3d41", fg="#ffffff", font=("Consolas", 9),
    relief="flat", padx=10, pady=4, cursor="hand2"
).pack(side="left", padx=(0, 6))

tk.Button(
    btn_bar, text="Очистить", command=clear_text,
    bg="#3a3d41", fg="#ffffff", font=("Consolas", 9),
    relief="flat", padx=10, pady=4, cursor="hand2"
).pack(side="left")

cell_size = 16
current_grid = [0] * 1024
last_used_codes = 0

canvas = tk.Canvas(
    root, width=32 * cell_size, height=32 * cell_size,
    highlightthickness=2, highlightbackground="#555555"
)
canvas.pack(padx=20, pady=10)

status_var = tk.StringVar()
status_label = tk.Label(
    root, textvariable=status_var, fg="#dcdcdc", bg="#1e1e1e",
    font=("Consolas", 9), wraplength=512, justify="left"
)
status_label.pack(padx=20, pady=(0, 10), fill="x")
def redraw():
    canvas.delete("all")
    for r in range(32):
        for c in range(32):
            color_idx = current_grid[r * 32 + c]
            x1, y1 = c * cell_size, r * cell_size
            canvas.create_rectangle(
                x1, y1, x1 + cell_size, y1 + cell_size,
                fill=PALETTE_HEX[color_idx], outline="#222222"
            )
    decoded, angle, flipped, used_codes = smart_decode(current_grid)
    if decoded is not None:
        orient = f"поворот {angle}°" + (", зеркало" if flipped else "")
        status_var.set(f"[ДЕКОДЕР OK | кодов: {used_codes}/490 | {orient}]\n{decoded}")
    else:
        status_var.set("[ДЕКОДЕР] Ошибка проверки пакета")

def on_generate(event=None):
    global current_grid, last_used_codes
    raw_text = text_box.get("1.0", "end-1c")
    try:
        current_grid, last_used_codes = encode_text_to_grid(raw_text)
        redraw()
    except ValueError as e:
        messagebox.showerror("Ошибка кодирования", str(e))

def save_png():
    file_path = filedialog.asksaveasfilename(
        title="Сохранить матрицу как PNG",
        defaultextension=".png",
        initialfile="rgb32_universal.png",
        filetypes=[("PNG изображения", "*.png")],
    )
    if not file_path:
        return
    try:
        png_bytes = grid_to_png_bytes(current_grid, scale=10)
        with open(file_path, "wb") as f:
            f.write(png_bytes)
        status_var.set(f"[СОХРАНЕНО] {file_path}")
    except OSError as e:
        messagebox.showerror("Ошибка сохранения", str(e))

def load_png():
    global current_grid, last_used_codes
    file_path = filedialog.askopenfilename(
        title="Открыть матрицу RGB32U01",
        filetypes=[("PNG изображения", "*.png")],
    )
    if not file_path:
        return
    try:
        with open(file_path, "rb") as f:
            loaded_grid = png_bytes_to_grid(f.read())
        decoded, _, _, used_codes = smart_decode(loaded_grid)
        if decoded is None:
            messagebox.showerror("Ошибка декодирования", "Файл не содержит валидный пакет RGB32U01.")
            return
        current_grid = loaded_grid
        last_used_codes = used_codes
        text_box.delete("1.0", "end")
        text_box.insert("1.0", decoded)
        redraw()
    except Exception as e:
        messagebox.showerror("Ошибка открытия PNG", str(e))

tk.Button(
    btn_bar, text="Зашифровать", command=on_generate,
    bg="#0e639c", fg="#ffffff", font=("Consolas", 9, "bold"),
    relief="flat", padx=14, pady=4, cursor="hand2"
).pack(side="right")

controls_frame = tk.Frame(root, bg="#1e1e1e")
controls_frame.pack(pady=(0, 15))

def rotate_90():
    global current_grid
    current_grid = transform_grid(current_grid, 1, False)
    redraw()

def flip_horizontal():
    global current_grid
    current_grid = transform_grid(current_grid, 0, True)
    redraw()

tk.Button(
    controls_frame, text="Повернуть на 90°", command=rotate_90,
    bg="#333333", fg="#ffffff", font=("Consolas", 9),
    relief="flat", padx=10, pady=4, cursor="hand2"
).pack(side="left", padx=4)

tk.Button(
    controls_frame, text="Отразить зеркально", command=flip_horizontal,
    bg="#333333", fg="#ffffff", font=("Consolas", 9),
    relief="flat", padx=10, pady=4, cursor="hand2"
).pack(side="left", padx=4)

tk.Button(
    controls_frame, text="Скачать PNG", command=save_png,
    bg="#2e7d32", fg="#ffffff", font=("Consolas", 9, "bold"),
    relief="flat", padx=10, pady=4, cursor="hand2"
).pack(side="left", padx=4)

tk.Button(
    controls_frame, text="Открыть PNG", command=load_png,
    bg="#6a1b9a", fg="#ffffff", font=("Consolas", 9, "bold"),
    relief="flat", padx=10, pady=4, cursor="hand2"
).pack(side="left", padx=4)

on_generate()
root.mainloop()
