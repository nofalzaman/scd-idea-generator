import json

from build_images import ROOT, modules

print(
    "matrix="
    + json.dumps(
        {
            "include": [
                {"module": name, "dockerfile": path.relative_to(ROOT).as_posix()} for name, path in modules()
            ]
        }
    )
)
