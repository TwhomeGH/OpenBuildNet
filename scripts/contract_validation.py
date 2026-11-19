"""載入本機契約 Schema，並明確啟用日期時間格式驗證。"""
import json
from pathlib import Path


def validator_for(schema_path):
    """使用同目錄內的 Schema 建立驗證器。

        Args:
            schema_path: 選定的 .schema.json 路徑。

        Returns:
            使用本機參照並啟用日期檢查的 Draft202012Validator。

        Raises:
            ImportError: 缺少契約驗證依賴。
            ValueError: Schema 檔名或日期檢查器不可用。
            OSError: 無法讀取 Schema。"""
    from jsonschema import Draft202012Validator, FormatChecker
    from referencing import Registry, Resource

    schema_path = Path(schema_path).resolve()
    schemas = {}
    registry = Registry()
    for path in schema_path.parent.glob("*.schema.json"):
        schema = json.loads(path.read_text(encoding="utf-8-sig"))
        schema["$id"] = path.resolve().as_uri()
        Draft202012Validator.check_schema(schema)
        schemas[path.resolve()] = schema
        registry = registry.with_resource(schema["$id"], Resource.from_contents(schema))
    if schema_path not in schemas:
        raise ValueError("schema filename must end with .schema.json")
    checker = FormatChecker()
    if "date-time" not in checker.checkers:
        raise ValueError("date-time format support is required")
    return Draft202012Validator(schemas[schema_path], registry=registry, format_checker=checker)
