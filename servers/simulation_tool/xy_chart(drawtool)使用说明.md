# 功能说明

本工具读取 JSON 配置，将一组或多组 XY 数据绘制为曲线图并自动保存。

## 绘图能力

- 支持普通折线图（`chart_type: "line"`）与红色箭头图（`chart_type: "stem"`）。
- 支持一组或多组曲线。
- 支持图表标题、X/Y 轴标题、图例和 Mark。
- 支持 PNG、JPG、JPEG，默认 PNG。
- 输出图片固定为 1600×1000。
- 折线图自动生成不同颜色，并组合不同线型和标记，显示右侧图例。
- 箭头图固定红色、不连接相邻点、不显示右侧图例；竖线从 Y 轴下边界指向数据点，多组数据共用相同样式，相同 X 坐标可能重叠。
- 箭头图会自动给 Y 轴下边界留出箭头空间，最低数据点仍可完整显示。
- `show_window=false` 时全程后台运行；`true` 时在图片落盘后显示结果窗口。



## 运行要求

EXE 带管理员权限清单（`requireAdministrator`）。手工在命令行运行时由 Windows 请求 UAC；由 MCP 服务调用时，服务进程不是管理员则 Windows **不弹 UAC、直接拒绝启动**（WinError 740），`draw_chart` 返回 `EXE_NEEDS_ELEVATION`。成功退出码为 `0`；失败退出码为 `1`。



# 传参说明

调用格式：`<EXE 路径> <配置文件路径>`。

⚠️ 下表是 **EXE 配置文件**（直接调用 `drawtool.exe`）的口径。`draw_chart` 工具的参数名相同、默认值不同：`chart_type` 默认 `line`、`image_path` 留空落到默认产物目录、`show_window` 默认 `false`、`file_stem` 默认 `chart` —— 标注为「必填 是」的字段在工具侧都可以不传。

| 参数 | 类型 | 必填 | 说明 |
| --- | --- | --- | --- |
| `chart_title` | string | 否 | 图表标题；空字符串表示不显示 |
| `chart_type` | string | 是 | 只允许 `line` 或 `stem`；`line` 折线图，`stem` 红色箭头图 |
| `x_axis_title` | string | 否 | X 轴标题 |
| `y_axis_title` | string | 否 | Y 轴标题 |
| `series` | array | 是 | 非空数据组数组 |
| `series[].name` | string | 否 | 缺失或为空时图例框仍在但不显示文字；已提供名称必须唯一 |
| `series[].points` | number[][] | 是 | 非空 `[x,y]` 数组，数值必须有限 |
| `marks` | array | 否 | Mark 数组 |
| `marks[].series` | string | 是 | 必须精确匹配已有曲线名称 |
| `marks[].point` | number[2] | 是 | 必须精确匹配该曲线的数据点 |
| `marks[].label` | string | 否 | 缺失或为空时只显示 Mark 点，不显示文字；坐标需手动写入标签 |
| `show_window` | boolean | 否 | 默认 `true`；Agent 自动化应设为 `false` |
| `image_path` | string | 是 | 输出目录路径，不含文件名；不存在时自动创建 |
| `image_format` | string | 否 | `png`、`jpg`、`jpeg`，默认 `png` |


## 图表类型差异

- `line`：连接相邻数据点，自动为不同系列生成颜色、线型和右侧图例。
- `stem`：固定红色细线和向上箭头，不连接相邻数据点；使用完整绘图区，不显示右侧图例。
- `stem` 多组数据共用同一红色样式，X 坐标相同或接近时箭头会重叠 —— 建议一次只画一组，或每组分别出图。


## 输出文件

文件名使用配置文件名去掉 `.json` 后拼接扩展名。假设配置文件名为 `<配置文件名>.json`：

- PNG：`<配置文件名>.png`
- JPG：`<配置文件名>.jpg`
- JPEG：`<配置文件名>.jpeg`

## 返回 JSON

成功：

```json
{"status":"success","message":"绘图完成","image_path":"<输出目录>\\<配置文件名>.png","error_code":null}
```

失败：

```json
{"status":"error","message":"image_path 必须是目录：<输出目录>","image_path":null,"error_code":1}
```

stdout 仅一个 JSON；所有可捕获错误及原因都放在 `message`。

Mark 的 `point` 只用于定位，不会自动显示坐标；如需显示坐标，请在 `label` 中写明，例如 `"峰值 (2, 4)"`。


# 示例文档

示例配置为 `manual_config.json`，`chart_type` 取 `"line"`（折线图）、`show_window` 取 `false`（后台落盘即退出）。

如需红色箭头图，把 `chart_type` 改成 `"stem"`。`stem` 不显示右侧图例，多组数据共用红色样式，涉及多条曲线时优先用 `"line"`，或每组数据分别生成一张图。

完整示例配置（可直接存成 `manual_config.json`）：

```json
{
  "chart_title": "三温度放大器增益曲线",
  "chart_type": "line",
  "x_axis_title": "频率 (GHz)",
  "y_axis_title": "增益 (dB)",
  "series": [
    {
      "name": "增益-25°C",
      "points": [
        [0.1, 10.2],
        [0.25, 10.8],
        [0.5, 11.8],
        [1.0, 13.2],
        [2.0, 15.4],
        [4.0, 18.7],
        [6.0, 21.5],
        [8.0, 22.4],
        [10.0, 21.9],
        [12.0, 20.8],
        [14.0, 19.5],
        [16.0, 17.6],
        [18.0, 15.1],
        [20.0, 12.0]
      ]
    },
    {
      "name": "增益-55°C",
      "points": [
        [0.1, 9.8],
        [0.25, 10.4],
        [0.5, 11.4],
        [1.0, 12.8],
        [2.0, 15.0],
        [4.0, 18.3],
        [6.0, 21.1],
        [8.0, 22.0],
        [10.0, 21.5],
        [12.0, 20.4],
        [14.0, 19.1],
        [16.0, 17.2],
        [18.0, 14.7],
        [20.0, 11.6]
      ]
    },
    {
      "name": "增益-85°C",
      "points": [
        [0.1, 9.5],
        [0.25, 10.1],
        [0.5, 11.0],
        [1.0, 12.5],
        [2.0, 14.7],
        [4.0, 18.0],
        [6.0, 20.8],
        [8.0, 21.7],
        [10.0, 21.2],
        [12.0, 20.1],
        [14.0, 18.8],
        [16.0, 16.9],
        [18.0, 14.4],
        [20.0, 11.2]
      ]
    }
  ],
  "marks": [
    {
      "series": "增益-25°C",
      "point": [8.0, 22.4],
      "label": "25°C 峰值"
    },
    {
      "series": "增益-55°C",
      "point": [8.0, 22.0],
      "label": "55°C 峰值"
    },
    {
      "series": "增益-85°C",
      "point": [8.0, 21.7],
      "label": "85°C 峰值"
    },
    {
      "series": "增益-25°C",
      "point": [16.0, 17.6],
      "label": "高频滚降"
    }
  ],
  "show_window": false,
  "image_path": "C:\\PlotOutput",
  "image_format": "png"
}
```


## 管理员运行

```

.\drawtool.exe .\manual_config.json

```

启动时确认 UAC（由管理员身份的 MCP 服务调用时不会弹，非管理员则直接 740 失败）。示例 `show_window=false`，落盘后即退出；改成 `true` 才会在图片落盘后显示结果窗口，需关窗后命令才继续。

当前配置使用 PNG，输出：

```text
C:\PlotOutput\manual_config.png
```

返回：

```json
{"status":"success","message":"绘图完成","image_path":"C:\\PlotOutput\\manual_config.png","error_code":null}
```


## 相对路径说明

命令行中的 EXE 路径和配置文件路径支持相对于当前工作目录。配置中的 `image_path` 是输出目录，目前必须填写绝对路径。




