# Portable configuration reference

## Required app layout

```text
<app-root>/
├── 本地自动盖章软件.exe
├── START_APP.bat
├── _internal/
├── config/
│   ├── companies.json
│   └── templates.json
├── stamps/
│   └── company-seal.png
└── data/
```

Move the whole app root. Do not copy only the EXE.

## companies.json schema

```json
{
  "companies": [
    {
      "id": "stable-lowercase-id",
      "name": "Exact Company Name",
      "aliases": ["Optional Exact Alias"],
      "stamp_path": "stamps/company-seal.png",
      "stamp_sha256": "64-CHARACTER-UPPERCASE-SHA256"
    }
  ]
}
```

- Keep `id` stable and unique.
- Match `name` and every alias exactly; do not use fuzzy aliases for different legal entities.
- Use `stamps/<basename>.png`, with forward slashes and no drive letter.
- Recompute SHA256 only when the intended PNG bytes changed.
- Add or remove array entries to change the number of companies.

## Common failures

- `Invalid \escape`: a JSON string contains a single Windows backslash. Replace the entire absolute path with `stamps/file.png`; do not merely change the drive letter.
- `公章文件不存在`: the configured basename differs from the file in `stamps/`, or the whole folder was not copied.
- `公章哈希校验失败`: the PNG bytes changed or the hash belongs to another file. Verify authorization, then regenerate the hash.
- `无法读取公司配置`: validate JSON syntax and ensure the file is named `companies.json`, not `companies.json.txt`.
- Template mismatch: do not alter `templates.json` unless the contract or invoice layout changed.
- Application will not start: verify that `_internal/` and the EXE were copied together and are not quarantined.

## Manual JSON validation

From the app root:

```powershell
Get-Content -Raw -Encoding UTF8 ".\config\companies.json" | ConvertFrom-Json
```

No red error means the JSON syntax is valid. Still run the bundled validation script to check paths and hashes.
