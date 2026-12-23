# Minimal reproduction of the root cause with the code from main: iteration order of a set of strings depends on PYTHONHASHSEED.
items = [("2330", "a", "TWSE"), ("2317", "b", "TWSE"), ("1234", "c", "TWSE"), ("6488", "d", "TPEX"), ("0050", "e", "TWSE"), ("9999", "f", "TWSE")]
existing = {}
new = [dict(code=c, market=m, name=n) for c, n, m in {(c, n, m) for c, n, m in items if (c, m) not in existing}]  # main: repository.ensure_securities
print([x["code"] for x in new])
