# md2pdf

一行命令把 Markdown 转成排好版的 PDF。没有第三方 Python 依赖：`pandoc` 转 HTML，本机 Chromium 内核浏览器打印成 PDF。

```
$ md2pdf example.md
  ⠹ ███████████████░░░░░░░  68%  3/5  HTML -> PDF       1.8s
example.pdf  (1.2 KB in, 24.6 KB out)
```

## 依赖

| 组件 | 用途 | 缺失时 |
| :--- | :--- | :--- |
| Python 3.8+ | 运行脚本 | 自行安装 |
| pandoc | Markdown → HTML | 提示后询问是否自动安装 |
| Chrome / Edge / Chromium | HTML → PDF（headless 打印） | 提示后询问是否自动安装 |

自动安装走系统包管理器：Windows `winget`/`choco`，macOS `brew`，Linux `apt`/`dnf`/`pacman`。没有可用包管理器、或来源不是终端时，只打印安装命令，不会擅自执行。

先体检：

```bash
python md2pdf.py --check
```

```
pandoc   : pandoc 3.11
renderer : chrome.exe (Google Chrome 158.0.8127.108)
python   : 3.11.9
platform : Windows-10-10.0.26300-SP0
```

## 用法

```bash
python md2pdf.py example.md                 # -> ./example.pdf
python md2pdf.py example.md -o build/doc.pdf
python md2pdf.py example.md --css brand.css  # 追加自定义样式
```

安装成全局命令：

```bash
# Linux / macOS
chmod +x md2pdf.py && ln -s "$PWD/md2pdf.py" /usr/local/bin/md2pdf

# Windows：把 md2pdf.cmd 所在目录加入 PATH
md2pdf example.md
```

## 选项

| 参数 | 说明 |
| :--- | :--- |
| `-o, --output PATH` | 输出路径，默认与输入同名 `.pdf` |
| `--css FILE` | 在内置样式之后追加 CSS |
| `--check` | 只做工具链检测 |
| `--no-progress` | 用逐行日志代替进度条（适合 CI） |
| `--keep-html` | 保留中间 HTML，便于排查版式 |
| `-V, --version` | 版本 |

退出码：`0` 成功，`1` 转换失败或缺依赖，`2` 参数/文件错误，`130` 中断。

## 流程

1. 读入 Markdown，检测 pandoc 与浏览器，缺则询问安装。
2. `pandoc -f gfm -t html5 --wrap=none` 产出正文。
3. 套进内置排版模板（A4、页边距、表格/引用块/标题层级样式）。
4. 浏览器 `--headless=new --print-to-pdf` 打印，校验 `%PDF-` 头。
5. 写出 PDF，中间文件在临时目录，用完即删。

内置样式面向长文档：A4、20mm 页边距、标题不落页尾、表头跨页重复、斑马纹表格、引用块浅底。要改就写自己的 `--css`，别改脚本。

## 环境变量

`PYTHONIOENCODING=utf-8` 可保证中文终端里进度条字符不报错（脚本会自动回退到 ASCII 字符）。

## License

MIT
