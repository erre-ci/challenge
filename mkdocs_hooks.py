"""MkDocs hook: the README is the home page of the site and CONTRIBUTING.md one of its pages."""
import pathlib
import re

from mkdocs.structure.files import File

REPOSITORY = "https://github.com/erre-ci/challenge/blob/main/"
# Sections of the README that only list links: the site has its own menu.
MENUS = ("Table of contents", "Documentation")


def on_files(files, config):
    root = pathlib.Path(config.config_file_path).parent
    for source, page in (("README.md", "index.md"), ("CONTRIBUTING.md", "CONTRIBUTING.md")):
        text = (root / source).read_text()
        for title in MENUS:
            text = re.sub(rf"^## {title}\n.*?(?=^## )", "", text, flags=re.M | re.S)
        # In the site the pages of docs/ are in the same folder as this page, and the licence stays on GitHub.
        text = text.replace("](docs/", "](").replace("](LICENSE.txt)", f"]({REPOSITORY}LICENSE.txt)")
        files.append(File.generated(config, page, content=text))
    return files
