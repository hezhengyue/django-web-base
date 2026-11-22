# runtime/

便携 Python 运行时目录，**不进 Git**。

把便携 Python（Linux x86_64、CPython 3.12）解压到：

```text
runtime/python/
├── bin/python3.12      # 真正的解释器（ELF）
├── bin/pip
└── lib/python3.12/
```

`start.sh` 会优先使用 `runtime/python/bin/python3.12`，并兼容旧路径
`django/python3.12/bin/python3.12`。

目录名不再带版本号，升级 Python 时直接替换整个 `runtime/python/` 即可；
解释器文件名 `python3.12` 必须保留，它是 CPython 的真实版本名，不能改。

从 Windows 拷贝到 Linux 后若提示 `Permission denied` / 无法执行，补一次执行位：

```bash
chmod +x runtime/python/bin/python3.12 runtime/python/bin/pip*
```
