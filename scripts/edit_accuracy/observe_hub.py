"""What the Hugging Face client works out by itself, as JSON. Asks no server."""

import json

from huggingface_hub import constants
from huggingface_hub.community import deserialize_event
from huggingface_hub.file_download import hf_hub_url, repo_folder_name
from huggingface_hub.hf_api import repo_type_and_id_from_hf_id
from huggingface_hub.serialization import _base
from huggingface_hub.utils import filter_repo_objects, parse_datetime, validate_repo_id
from huggingface_hub.utils._cache_manager import HFCacheInfo, _format_size


def outcome(call, *given, **more):
    try:
        said = call(*given, **more)
        return said if isinstance(said, str) else repr(said)
    except Exception as exc:  # noqa: BLE001 - a crash is an outcome too
        return f"{type(exc).__name__}: {exc}"


def over(call, given):
    return {str(g): outcome(call, g) for g in given}


def shards(sizes, most):
    split = _base.split_state_dict_into_shards_factory(
        {f"t{i}": n for i, n in enumerate(sizes)},
        get_storage_size=lambda n: n,
        filename_pattern="model{suffix}.bin",
        max_shard_size=most,
    )
    return split.filename_to_tensors


def event(when):
    return deserialize_event(
        {
            "id": "1",
            "type": "commit",
            "createdAt": when,
            "author": {"name": "ada"},
            "data": {"subject": "x", "oid": "y"},
        }
    ).created_at


TIMES = [
    "2022-08-19T07:19:38Z",
    "2022-08-19T07:19:38.1Z",
    "2022-08-19T07:19:38.123Z",
    "2022-08-19T07:19:38.123456Z",
    "2022-08-19T07:19:38.123456789Z",
    "2022-08-19T07:19:38.000Z",
    "2022-08-19",
    "",
]
FILES = ["a.pdf", ".b.pdf", "data/c.json", "data/deep/d.json", "e.png", "x\\\\y.txt"]
IDS = [
    *("gpt2", "openai/gpt2", "a--b", "a..b", "a--b..c", "org/a--b", "org/a..b"),
    *("a/b/c", "x.git", "-a", "a-", "", "a b", "a-b.c_d"),
]
HF = "https://huggingface.co/"
SIZES = [0, 1, 999, 999.9, 1000, 1001, 1500, 10**6, 10**6 + 1, 10**9, 10**24, 10**27]
found = {
    "parse_datetime": over(parse_datetime, TIMES),
    "deserialize_event": over(event, TIMES),
    "_format_size": over(_format_size, SIZES),
    "size_on_disk_str": over(
        lambda n: (
            HFCacheInfo(
                size_on_disk=n,
                repos=frozenset(),
                warnings=[],
                incomplete_files=frozenset(),
            ).size_on_disk_str
        ),
        SIZES,
    ),
    "split_state_dict_into_shards_factory": {
        f"{sizes}, at most {most!r}": outcome(shards, sizes, most)
        for sizes, most in [
            ([4, 4], 10),
            ([5, 5], 10),
            ([4, 6, 1], 10),
            ([10], 10),
            ([10, 1], 10),
            ([11, 1], 10),
            ([1, 2, 3, 4, 5], 5),
            ([], 10),
            ([4000, 6000], "10KB"),
            ([4000, 5000], "10KB"),
            ([1], "10"),
        ]
    },
    "parse_size_to_int": over(
        _base.parse_size_to_int, ["5MB", "5 MB", " 1gb ", "1.5KB", "5", "xMB"]
    ),
    "hf_hub_url": {
        f"{repo}, {name}, {more}": outcome(hf_hub_url, repo, name, **more)
        for repo, name, more in [
            ("gpt2", "config.json", {}),
            ("org/m", "a b.txt", {}),
            ("org/m", "x.bin", {"revision": "main"}),
            ("org/m", "x.bin", {"revision": "refs/pr/1"}),
            ("org/m", "x.bin", {"revision": "a b"}),
            ("org/m", "x.bin", {"repo_type": "dataset", "revision": "feature/x"}),
            ("org/m", "x.bin", {"subfolder": "deep/er"}),
            ("org/m", "x.bin", {"endpoint": "https://example.test"}),
            ("a--b", "x.bin", {}),
            ("a..b", "x.bin", {}),
            ("a/b/c", "x.bin", {}),
        ]
    },
    "repo_folder_name": {
        i: outcome(repo_folder_name, repo_id=i, repo_type="model") for i in IDS
    },
    "validate_repo_id": over(validate_repo_id, [*IDS, None, 3]),
    "repo_type_and_id_from_hf_id": over(
        repo_type_and_id_from_hf_id,
        [
            *("gpt2", "org/m", "datasets/x", "dataset/org/x", "hf://org/m"),
            *(HF + "org/m", HF + "datasets/org/x", HF + "gpt2", "huggingface.co/org/m"),
            *(HF + "datasets/x", HF + "buckets/org/x", "a/b/c/d", "nothing/org/x"),
        ],
    ),
    "filter_repo_objects": {
        f"{FILES}, allow {allow}, ignore {ignore}": outcome(
            lambda: list(
                filter_repo_objects(FILES, allow_patterns=allow, ignore_patterns=ignore)
            )
        )
        for allow, ignore in [
            (None, None),
            ("*.pdf", None),
            (None, "*.pdf"),
            ("*.pdf", ".*"),
            (["data/", "*.png"], []),
            ([], None),
            (None, []),
            (None, ["data/", "x/*"]),
            ("*", "*"),
        ]
    },
}
assert constants.ENDPOINT + "/" == HF
print(json.dumps(found))
