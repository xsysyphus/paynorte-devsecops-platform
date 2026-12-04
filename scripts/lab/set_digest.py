"""Troca a imagem e o digest de um overlay. Uso: set_digest.py <arquivo> <imagem> <digest>"""

import re
import sys
from pathlib import Path


def main() -> int:
    path, image, digest = Path(sys.argv[1]), sys.argv[2], sys.argv[3]
    if not re.fullmatch(r"sha256:[0-9a-f]{64}", digest) or not re.fullmatch(r"[a-z0-9.:/_-]+", image):
        sys.stderr.write("imagem ou digest inválido\n")
        return 2
    text = path.read_text(encoding="utf-8")
    text, names = re.subn(r"^(    newName: )\S+$", rf"\g<1>{image}", text, flags=re.M)
    text, digests = re.subn(r"^(    digest: )sha256:[0-9a-f]{64}$", rf"\g<1>{digest}", text, flags=re.M)
    if (names, digests) != (1, 1):
        sys.stderr.write("o overlay precisa ter exatamente uma imagem\n")
        return 1
    path.write_text(text, encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
