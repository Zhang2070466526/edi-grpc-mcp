"""EDA 原理图扩展操作工具 — 内置器件 / 清空原理图 / 连线 / 批量器件变换 / 布局优化。

list_ideal_components                   列出内置器件类型及说明（只读，无需工程）
add_ideal_component                     按指定坐标新增内置器件（工厂默认参数）
clear_schematic                         清空原理图全部器件和网段（破坏性，需 confirm_clear）
add_wire                                连接两个器件的指定引脚
delete_wire                             删除两个器件指定引脚之间的直连线段
update_schematic_components_transform   批量设置器件位置/旋转/镜像
get_schematic_layout_endpoints          获取原理图各链路可选布局端点（只读分析）
run_schematic_layout                    按指定端点执行原理图优化布局
"""

from __future__ import annotations

import math
from typing import Any

from proto import ecserver_pb2
from servers.eda.config import require_project_path
from servers.eda.grpc_client import call_grpc
from servers.common.utils import (require_nonempty, error_response, require_position, require_uuid,
                           lift_details)
from servers import mcp


@mcp.tool()
def list_ideal_components(timeout_seconds: int = 60) -> dict[str, Any]:
    """列出EDI软件内置器件类型及其简要说明，是add_ideal_component接口调用的前置步骤。

    用法："列出内置器件类型"、"有哪些内置器件可用"

    该接口全局调用一次即可，接口在软件未更新前不会发生变化。

    Args:
        timeout_seconds: 最长等待秒数，默认 60。

    Returns:
        {"success": True, "components": [...], "total": 111}

        列表类工具只用顶层「复数键 + total」，业务数据不再放在
        details 里（不做旧键兼容）；与 `list_schematic_components` / `list_epp_projects` 同一套取法。
    """
    result = call_grpc(
        ecserver_pb2.LIST_IDEAL_COMPONENTS, {},
        timeout_seconds,
        max_timeout_seconds=300,
    )
    if result.get("success"):
        # 列表类工具只用顶层「复数键 + total」，业务数据不再放在 details 里
        lift_details(result)
        result["message"] = "内置器件查询成功"
    return result


@mcp.tool()
def add_ideal_component(
        project_path: str,
        component_type: str,
        position: dict,
        timeout_seconds: int = 120,
) -> dict[str, Any]:
    """按指定坐标新增内置器件（如 R/C/L），只放置不设属性；器件类型名用 list_ideal_components 查。

    用法："在 (100,200) 处放一个电阻 R"

    严格按指定场景坐标放置，不做网格吸附、自动排布或重叠避让。component_type 必须是
    list_ideal_components 接口返回数据中存在的 component_type（区分大小写）。
    只放置器件、不修改器件属性，后续参数设置使用 update_components_from_schematic。

    Args:
        project_path: .epp 工程文件绝对路径。
        component_type: 内置器件类型名，必须来自 list_ideal_components 返回（非空、区分大小写，如 "R"）。
        position: 场景坐标对象 {"x": 100, "y": 200}（x/y 均为有限数值）。
        timeout_seconds: 最长等待秒数，默认 120。

    Returns:
        gRPC 统一返回结构，成功时 details 含 instance_name。
    """
    resolved, err = require_project_path(project_path)
    if err:
        return err
    component_type, err = require_nonempty(component_type, label="component_type")
    if err:
        return err
    pos, err = require_position(position)
    if err:
        return err
    return call_grpc(
        ecserver_pb2.ADD_IDEAL_COMPONENT,
        {"project_path": resolved, "component_type": component_type, "position": pos},
        timeout_seconds,
        max_timeout_seconds=300,
    )


@mcp.tool()
def clear_schematic(
        project_path: str,
        confirm_clear: bool = False,
        timeout_seconds: int = 300,
) -> dict[str, Any]:
    """清空工程原理图全部器件和网段并保存（破坏性，需 confirm_clear=True 才执行）。

    用法："清空这个工程的原理图"

    ⚠️ 此操作会删除原理图全部器件（含控制器、Var、Out）、独立文本以及全部网段、
    连线和连接点，并保存工程，原内容不可恢复。仅需提供 .epp 工程路径；调用即
    表示确认清空，不额外弹出确认窗口。

    Args:
        project_path: .epp 工程文件绝对路径。
        confirm_clear: 必须显式传 True 才会执行（双重确认）。
        timeout_seconds: 最长等待秒数，默认 300。

    Returns:
        gRPC 统一返回结构，成功提示或失败原因在 message 中。
    """
    resolved, err = require_project_path(project_path)
    if err:
        return err
    if not confirm_clear:
        return error_response(
            "CLEAR_CONFIRMATION_REQUIRED",
            "clear_schematic 会清空原理图全部器件和网段并保存；确认后请同时传 confirm_clear=true",
            warning="本操作将清空原理图全部内容且不可恢复",
        )
    return call_grpc(
        ecserver_pb2.CLEAR_SCHEMATIC,
        {"project_path": resolved},
        timeout_seconds,
        max_timeout_seconds=300,
    )


def _wire_endpoints_payload(
        project_path: str,
        first_instance_name: str,
        first_pin_index: int,
        second_instance_name: str,
        second_pin_index: int,
        *,
        self_connect_message: str,
) -> tuple[dict[str, Any] | None, dict[str, Any] | None]:
    """ADD_WIRE / DELETE_WIRE 共用的五字段校验与 payload 组装。

    两个事件的服务端字段和校验规则完全相同（两端可互换），差异只在自连接提示语。
    返回 (payload, None)；校验失败返回 (None, error_response)。
    """
    resolved, err = require_project_path(project_path)
    if err:
        return None, err
    first_instance_name, err = require_nonempty(first_instance_name, label="first_instance_name")
    if err:
        return None, err
    second_instance_name, err = require_nonempty(second_instance_name, label="second_instance_name")
    if err:
        return None, err
    for label, v in (("first_pin_index", first_pin_index), ("second_pin_index", second_pin_index)):
        if not isinstance(v, int) or isinstance(v, bool) or not (0 <= v <= 2147483647):
            return None, error_response("INVALID_PARAMETERS", f"{label} 必须是 0~2147483647 的整数")
    if first_instance_name == second_instance_name and first_pin_index == second_pin_index:
        return None, error_response("INVALID_PARAMETERS", self_connect_message)
    return {
        "project_path": resolved,
        "first_instance_name": first_instance_name,
        "first_pin_index": first_pin_index,
        "second_instance_name": second_instance_name,
        "second_pin_index": second_pin_index,
    }, None


@mcp.tool()
def add_wire(
        project_path: str,
        first_instance_name: str,
        first_pin_index: int,
        second_instance_name: str,
        second_pin_index: int,
        timeout_seconds: int = 120,
) -> dict[str, Any]:
    """连接指定工程对应原理图中的两个器件的指定引脚，按需创建或合并网段并保存。

    用法："把 R1 的 0 号引脚连到 C1 的 0 号引脚"

    器件引脚可以在 list_schematic_components 和 get_schematic_component_info 获取。
    pin_index 是 0 开始的内部引脚编号（不是界面显示的端口名称），必须是
    0~2147483647 的整数。拒绝同一引脚自连接。新增连线及网段合并作为可撤销操作，
    提交后保存工程；保存失败时撤销本次操作。

    Args:
        project_path: .epp 工程文件绝对路径。
        first_instance_name: 第一个器件的实例名（非空字符串）。
        first_pin_index: 第一个器件的引脚编号（0 开始的整数）。
        second_instance_name: 第二个器件的实例名（非空字符串）。
        second_pin_index: 第二个器件的引脚编号（0 开始的整数）。
        timeout_seconds: 最长等待秒数，默认 120。

    Returns:
        gRPC 统一返回结构，成功提示或失败原因在 message 中。
    """
    payload, err = _wire_endpoints_payload(
        project_path, first_instance_name, first_pin_index,
        second_instance_name, second_pin_index,
        self_connect_message="不能连接同一器件的同一引脚（自连接）",
    )
    if err:
        return err
    return call_grpc(ecserver_pb2.ADD_WIRE, payload, timeout_seconds, max_timeout_seconds=300)


@mcp.tool()
def delete_wire(
        project_path: str,
        first_instance_name: str,
        first_pin_index: int,
        second_instance_name: str,
        second_pin_index: int,
        timeout_seconds: int = 120,
) -> dict[str, Any]:
    """删除指定工程内两个器件指定引脚之间的直连线段，保留器件和其余连线。

    用法："把 R1 的 0 号引脚到 C1 的 1 号引脚之间的连线删掉"

    只删除两个引脚间唯一的直连线段；同属一个网段但没有直连、或存在多条直连无法唯一定位时，
    任务失败且不改动工程。删除后按需拆分网段并保存，保存失败则撤销。两端可互换。
    引脚编号是 0 开始的内部引脚编号（与 add_wire 同一口径，用 list_schematic_components /
    get_schematic_component_info 获取）。

    Args:
        project_path: .epp 工程文件绝对路径。
        first_instance_name: 第一个器件的实例名（非空字符串）。
        first_pin_index: 第一个器件的引脚编号（0 开始的整数）。
        second_instance_name: 第二个器件的实例名（非空字符串）。
        second_pin_index: 第二个器件的引脚编号（0 开始的整数）。
        timeout_seconds: 最长等待秒数，默认 120。

    Returns:
        gRPC 统一返回结构，成功提示或失败原因在 message 中。
    """
    payload, err = _wire_endpoints_payload(
        project_path, first_instance_name, first_pin_index,
        second_instance_name, second_pin_index,
        self_connect_message="不能删除同一器件的同一引脚（自连接）",
    )
    if err:
        return err
    return call_grpc(ecserver_pb2.DELETE_WIRE, payload, timeout_seconds, max_timeout_seconds=300)


@mcp.tool()
def update_schematic_components_transform(
        project_path: str,
        components: list[dict],
        timeout_seconds: int = 120,
) -> dict[str, Any]:
    """批量设置原理图器件的位置、旋转角度和镜像状态（对齐/挪位/批量旋转镜像；坐标为场景值，按 12.5 网格吸附）。

    用法："把 R1 移到 (100,200) 并旋转 90 度"、"批量镜像这几个器件"、"把这四个器件对齐到同一水平线"

    按实例 uuid 或 instance_name 定位器件；position / rotation_deg / mirrored_horizontal /
    mirrored_vertical 均为目标绝对状态，省略的字段保持原值。整批一起校验，任一项非法则整批
    不修改；存在实际修改时形成一个撤销操作并保存，保存失败回滚。

    坐标口径（实测）：position 是原理图场景坐标，与 get_schematic_component_info 返回的
    position 同一套，不是毫米也不是截图像素；落位按工程网格吸附——请求 y=120 实际会落到
    125。以返回的 position 为准，别拿请求值当结果，否则会误判成"没生效"。
    取现值用 get_schematic_component_info，或 list_schematic_components 一次带出
    （列表接口同步返回几何）。

    限制与副作用（均实测）：
        - 目标为 InsertText 时整批拒绝：文本框不能用本工具挪。
        - 只改器件几何，不重算传输线/键合线参数：挪了器件后相邻 EBOND 的 Length 仍是原值，
          需要自己用 update_components_from_schematic 同步，否则仿真口径与实际布局不一致。
        - 同一批次不能重复指定同一器件（uuid 与名称各指定一次也算重复）。
        - 器件不存在、字段非法时整批不修改，不会出现"改了一半"的状态。
        - rotation_deg 归一化到 [0, 360)：450 等效 90，-90 等效 270；两个镜像字段是目标绝对
          状态，重复发同一状态不会来回翻转。

    Args:
        project_path: .epp 工程文件绝对路径。
        components: 非空数组，每项 {uuid?, instance_name?, position?, rotation_deg?, mirrored_horizontal?, mirrored_vertical?}。
            每项至少提供 uuid 或 instance_name，且至少一个变换字段。
        timeout_seconds: 最长等待秒数，默认 120。

    Returns:
        gRPC 统一返回结构，成功时 details 含 project_path / component_count / components（本批器件更新后完整信息，含引脚坐标）。
        返回可直接自证：每项的 position / rotation_deg / mirrored_* 是落位后的实际值，pins 里的
        引脚坐标会随旋转和镜像变化（如镜像后 pin0 从左侧翻到右侧），据此核对方向，不必再查一次。
    """
    resolved, err = require_project_path(project_path)
    if err:
        return err
    if not isinstance(components, list) or not components:
        return error_response("INVALID_PARAMETERS", "components 必须是非空数组")

    cleaned: list[dict] = []
    for i, item in enumerate(components):
        where = f"components[{i}]"
        if not isinstance(item, dict):
            return error_response("INVALID_PARAMETERS", f"{where} 必须是对象")

        out: dict[str, Any] = {}
        # 标识符：uuid（须合法 UUID）或 instance_name（非空字符串），至少一个
        if item.get("uuid") is not None:
            uid, uerr = require_uuid(item["uuid"], label=f"{where}.uuid")
            if uerr:
                return uerr
            out["uuid"] = uid
        if item.get("instance_name") is not None:
            name, nerr = require_nonempty(item["instance_name"], label=f"{where}.instance_name")
            if nerr:
                return nerr
            out["instance_name"] = name
        if "uuid" not in out and "instance_name" not in out:
            return error_response("INVALID_PARAMETERS",
                                  f"{where} 至少要提供 uuid 或 instance_name 之一")

        transform_keys = ("position", "rotation_deg", "mirrored_horizontal", "mirrored_vertical")
        if not any(k in item for k in transform_keys):
            return error_response("INVALID_PARAMETERS",
                                  f"{where} 至少要提供一个变换字段（{'/'.join(transform_keys)}）")

        if "position" in item:
            pos, perr = require_position(item["position"])
            if perr:
                return error_response("INVALID_PARAMETERS", f"{where} {perr['message']}")
            if not (-1e9 <= pos["x"] <= 1e9 and -1e9 <= pos["y"] <= 1e9):
                return error_response("INVALID_PARAMETERS",
                                      f"{where}.position 的 x、y 必须在 [-1e9, 1e9] 范围内")
            out["position"] = pos
        if "rotation_deg" in item:
            r = item["rotation_deg"]
            if not isinstance(r, (int, float)) or isinstance(r, bool) or not math.isfinite(r):
                return error_response("INVALID_PARAMETERS", f"{where}.rotation_deg 必须是有限数值")
            out["rotation_deg"] = r
        for mf in ("mirrored_horizontal", "mirrored_vertical"):
            if mf in item:
                if not isinstance(item[mf], bool):
                    return error_response("INVALID_PARAMETERS", f"{where}.{mf} 必须是布尔值")
                out[mf] = item[mf]
        cleaned.append(out)

    # 实测：本事件不需要 payload 顶层的 sub_type / filters。
    #   - EDI 于 15:09 启动的那次实例，缺 sub_type 会 REJECTED「sub_type must be a non-empty string」，
    #     当时只能补上 sub_type/filters 才通；
    #   - EDI 重启后的实例，同一个 payload（只有 project_path + components）直接 SUCCEEDED，
    #     sub_type × filters 的 24 种组合（缺失/空串/null/数组/字符串）全部成功，说明二者均非必填。
    # 结论：不带这两个字段即可，代码保持最小 payload；若某天又出现 sub_type 报错，先看 EDI 进程/版本，
    # 不要以为是器件字段问题（报错措辞会误导）。
    return lift_details(
        call_grpc(
            ecserver_pb2.UPDATE_SCHEMATIC_COMPONENTS_TRANSFORM,
            {"project_path": resolved, "components": cleaned},
            timeout_seconds,
            max_timeout_seconds=300,
        ),
        extra=("project_path",),
    )


@mcp.tool()
def get_schematic_layout_endpoints(
        project_path: str,
        timeout_seconds: int = 120,
) -> dict[str, Any]:
    """获取原理图每条链路的可选布局端点（TermG / P_nToneG 器件），为 run_schematic_layout 提供起点候选。

    用法："看看这个原理图有哪些链路、每条链路能选哪些端点"

    只分析当前原理图的链路和端点，不修改器件位置、不修改连线、不保存工程。链路划分与正式布局
    使用相同的连通分区算法，所以返回的 chain_index 可直接用于后续 run_schematic_layout。
    端点候选为链路内的 TermG 和 P_nToneG 器件。

    Args:
        project_path: .epp 工程文件绝对路径。
        timeout_seconds: 最长等待秒数，默认 120。

    Returns:
        成功时顶层含 chains（每条 {chain_index, endpoint_instance_names}）、total（=chain_count）
        与 action，另有 runnable 表示「是否存在可布局链路且每条链路都有端点候选」。
        runnable=False 时附带 warning；有链路缺端点时另带 chains_without_endpoints
        （无候选的 chain_index 列表）——这些链路无法构造 run 请求，必须先调整原理图拓扑。
        chain_count=0 时 chains 为空数组、runnable=False。gRPC 统一返回结构。
    """
    resolved, err = require_project_path(project_path)
    if err:
        return err
    result = lift_details(
        call_grpc(
            ecserver_pb2.OPTIMIZE_SCHEMATIC_LAYOUT,
            {"project_path": resolved, "action": "get"},
            timeout_seconds,
            max_timeout_seconds=300,
        ),
        list_key="chains", count_key="chain_count", extra=("action",),
    )
    if result.get("success"):
        chains = result.get("chains") or []
        missing = [c.get("chain_index") for c in chains
                   if isinstance(c, dict) and not c.get("endpoint_instance_names")]
        # total=0 也算不可 run：没有链路时 run 的 chains 无从填写，不能报 runnable=True
        result["runnable"] = bool(chains) and not missing
        if missing:
            result["chains_without_endpoints"] = missing
            result["warning"] = (
                f"链路 {missing} 没有 TermG/P_nToneG 端点候选，无法构造 run 请求；"
                "需先调整原理图拓扑再执行布局"
            )
        elif not chains:
            result["warning"] = "当前原理图没有可布局的链路（chain_count=0），无法执行 run"
    return result


@mcp.tool()
def run_schematic_layout(
        project_path: str,
        chains: list[dict],
        timeout_seconds: int = 300,
) -> dict[str, Any]:
    """按指定端点执行原理图优化布局（器件重排布 + 网络重布线 + 保存工程）。

    用法："按这几条链路的端点把原理图布局优化一下"

    先调 get_schematic_layout_endpoints 拿到每条链路的端点候选，再为每条链路指定一个端点，
    把 {chain_index, endpoint_instance_name} 传进来。chains 必须覆盖原理图全部链路，
    chain_index 不能重复；端点名称匹配不区分大小写，返回规范实例名。

    Args:
        project_path: .epp 工程文件绝对路径。
        chains: 非空数组，每项 {chain_index: 整数≥1, endpoint_instance_name: 非空字符串}；
            必须覆盖全部链路、chain_index 不重复。
        timeout_seconds: 最长等待秒数，默认 300，上限 1800（布局可能较慢）。

    Returns:
        成功时顶层含 chains（每条 {chain_index, endpoint_instance_name} 为实际采用的规范实例名）、
        total（=chain_count）与 action。gRPC 统一返回结构。
    """
    resolved, err = require_project_path(project_path)
    if err:
        return err
    if not isinstance(chains, list) or not chains:
        return error_response("INVALID_PARAMETERS", "chains 必须是非空数组")
    cleaned: list[dict] = []
    seen: set[int] = set()
    for i, item in enumerate(chains):
        where = f"chains[{i}]"
        if not isinstance(item, dict):
            return error_response("INVALID_PARAMETERS", f"{where} 必须是对象")
        idx = item.get("chain_index")
        if not isinstance(idx, int) or isinstance(idx, bool) or idx < 1:
            return error_response("INVALID_PARAMETERS", f"{where}.chain_index 必须是 ≥1 的整数")
        if idx in seen:
            return error_response("INVALID_PARAMETERS", f"chain_index={idx} 在同一请求中重复")
        seen.add(idx)
        name, nerr = require_nonempty(item.get("endpoint_instance_name"),
                                      label=f"{where}.endpoint_instance_name")
        if nerr:
            return nerr
        cleaned.append({"chain_index": idx, "endpoint_instance_name": name})
    return lift_details(
        call_grpc(
            ecserver_pb2.OPTIMIZE_SCHEMATIC_LAYOUT,
            {"project_path": resolved, "action": "run", "chains": cleaned},
            timeout_seconds,
            max_timeout_seconds=1800,
        ),
        list_key="chains", count_key="chain_count", extra=("action",),
    )
