"""以本機 Schema 與日期時間檢查驗證契約 JSON 草案。"""
import argparse
import json
from pathlib import Path
import sys

from contract_validation import validator_for

def main():
    """驗證 Schema 與文件；全部符合回傳 0，資料不符回傳 1，工具錯誤回傳 2。"""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("schema", type=Path)
    parser.add_argument("documents", nargs="+", type=Path)
    args = parser.parse_args()
    try:
        from jsonschema.exceptions import SchemaError
        from referencing.exceptions import Unresolvable
    except ImportError:
        parser.exit(2, "Validation requires jsonschema[format-nongpl].\n")

    try:
        validator = validator_for(args.schema)
        valid = True
        for document in args.documents:
            instance = json.loads(document.read_text(encoding="utf-8-sig"))
            errors = sorted(validator.iter_errors(instance), key=lambda error: error.json_path)
            if errors:
                valid = False
                for error in errors:
                    print(f"{document}: {error.json_path}: {error.message}", file=sys.stderr)
            else:
                print(f"{document}: structure valid")
        return int(not valid)
    except (OSError, ValueError, SchemaError, Unresolvable) as error:
        parser.exit(2, f"{error}\n")


if __name__ == "__main__":
    raise SystemExit(main())
