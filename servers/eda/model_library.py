"""EDA 模型库 / 原理图库工具 — 模型分类/搜索 + MMS 导入 + 拓扑设计。

模型库领域：get_model_category_params / search_public_models / search_personal_models
为只读查询；add_performance_component 将模型库 Component 放置到原理图。

原理图库领域：design_schematic_topology 按需求描述设计电路拓扑并创建打开新工程。
"""

from __future__ import annotations

from typing import Any

from proto import ecserver_pb2
from servers.eda.config import require_project_path
from servers.eda.grpc_client import call_grpc
from servers.common.utils import error_response, require_nonempty, require_position, require_uuid
from servers import mcp


@mcp.tool()
def get_model_category_params(timeout_seconds: int = 60,
                              categories_only: bool = True) -> dict[str, Any]:
    """获取模型库全部子类及参数列表（search_public_models/search_personal_models 的前置：拿 sub_type 与参数 id）。

    用法："看看模型库有哪些分类"、"获取模型分类和参数"

    该任务不需要打开工程，也不需要 project_path。gRPC 服务转发到
    GrpcApiManager::CategoryParams，成功时将数组放入 data 字段。

    Args:
        timeout_seconds: 最长等待秒数，默认 60。
        categories_only: 默认 True——每个子类只保留标量字段（子类id/子类名称/总类id/总类名称），
            裁掉容器字段（参数列表，约 42KB 大头）。需要完整参数列表时显式传 False。

    Returns:
        gRPC 统一返回结构，业务字段 data 在 details 中（失败时 data 为空数组）。
    """
    result = call_grpc(
        ecserver_pb2.GET_MODEL_CATEGORY_PARAMS,
        {},
        timeout_seconds,
        max_timeout_seconds=300,
    )

    if categories_only and result.get("success"):
        data = result.get("details", {}).get("data")
        if isinstance(data, list):
            trimmed = []
            for item in data:
                if isinstance(item, dict):
                    trimmed.append({k: v for k, v in item.items()
                                    if not isinstance(v, (list, dict))})
                else:
                    trimmed.append(item)
            result.setdefault("details", {})["data"] = trimmed

    if result.get("success"):
        result["message"] = "模型分类参数获取成功"

    return result


def _search_models(
        sub_type: str,
        filters: list | None,
        task_type: int,
        timeout_seconds: int,
        limit: int = 0,
) -> dict[str, Any]:
    """按子类查询模型库（公共/个人复用，仅 task_type 不同）。"""
    sub_type, err = require_nonempty(sub_type, label="sub_type")
    if err:
        return err
    if filters is not None:
        if not isinstance(filters, list):
            return error_response("INVALID_PARAMETERS", "filters 必须是数组")
        for item in filters:
            if not isinstance(item, dict):
                return error_response("INVALID_PARAMETERS", "filters 每个元素必须是对象 {key, min, max}")
            if not isinstance(item.get("key"), str) or not item.get("key"):
                return error_response("INVALID_PARAMETERS", "filters 每个元素需要非空字符串 key")
            if "min" not in item and "max" not in item:
                return error_response("INVALID_PARAMETERS", "filters 每个元素需要 min 或 max 至少一个")
    payload: dict[str, Any] = {
        "sub_type": sub_type,
        "filters": filters if filters is not None else [],
    }
    result = call_grpc(task_type, payload, timeout_seconds, max_timeout_seconds=300)
    if limit and limit > 0 and result.get("success"):
        data = (result.get("details") or {}).get("data")
        # 真实返回里 data 是 {"count": N, "results": [...]}；也可能是纯 list，两种形状都兼容。
        bucket = data.get("results") if isinstance(data, dict) else data
        if isinstance(bucket, list) and len(bucket) > limit:
            bucket[:] = bucket[:limit]  # 原地截断，dict 形状时 count 保留
            details = result.setdefault("details", {})
            details["returned"] = limit
            details["truncated"] = True
            # 把命中总数提到 details 顶层：与 returned/truncated 平级，
            # docstring 承诺的 details.count 才成立（原始 gRPC 只在 details.data.count）。
            if isinstance(data, dict) and "count" in data:
                details["count"] = data["count"]
    return result


@mcp.tool()
def search_public_models(
        sub_type: str,
        filters: list | None = None,
        timeout_seconds: int = 60,
        limit: int = 50,
) -> dict[str, Any]:
    """公共模型库检索（官方件）：按子类列出型号与参数。自己导入的件在个人库，用 search_personal_models。

    用法："查一下子类 61 的公共模型"、"搜索公共模型库"

    sub_type 是模型子类 ID（非空字符串），filters 数组原样转发给模型服务。

    Args:
        sub_type: 模型子类 ID（非空字符串，如 "61"）。
        filters: 过滤条件数组。每个元素为 {"key": "<参数id>", "min": 数值, "max": 数值}，key 取 get_model_category_params 返回的参数 id（如增益的 id 是 "gain"），min/max 二选一或都用（闭区间，单位见参数定义）。
         示例：筛选增益≥20dB → [{"key": "gain", "min": 20}]；
              叠加频段 → [{"key": "gain", "min": 20}, {"key": "min_freq", "min": 27000}]
        timeout_seconds: 最长等待秒数，默认 60。
        limit: 只返回前 N 条结果，默认 50；0 = 不限制（可能数百条 / MB 级响应）。截断时
          details.truncated=true，details.count 为命中总数。

    Returns:
        gRPC 统一返回结构，业务字段（code/message/data）在 details 中。
    """
    return _search_models(sub_type, filters, ecserver_pb2.SEARCH_PUBLIC_MODELS, timeout_seconds, limit)


@mcp.tool()
def search_personal_models(
        sub_type: str,
        filters: list | None = None,
        timeout_seconds: int = 60,
        limit: int = 50,
) -> dict[str, Any]:
    """个人模型库检索（自己导入的件）：按子类列出型号与参数。官方件在公共库，用 search_public_models。

    用法："查一下子类 61 的个人模型"、"搜索我的模型库"

    sub_type 是模型子类 ID（非空字符串），filters 数组原样转发给模型服务。

    Args:
        sub_type: 模型子类 ID（非空字符串，如 "61"）。
        filters: 过滤条件数组。每个元素为 {"key": "<参数id>", "min": 数值, "max": 数值}，key 取 get_model_category_params 返回的参数 id（如增益的 id 是 "gain"），min/max 二选一或都用（闭区间，单位见参数定义）。
         示例：筛选增益≥20dB → [{"key": "gain", "min": 20}]；
              叠加频段 → [{"key": "gain", "min": 20}, {"key": "min_freq", "min": 27000}]
        timeout_seconds: 最长等待秒数，默认 60。
        limit: 只返回前 N 条结果，默认 50；0 = 不限制（可能数百条 / MB 级响应）。截断时
          details.truncated=true，details.count 为命中总数。

    Returns:
        gRPC 统一返回结构，业务字段（code/message/data）在 details 中。
    """
    return _search_models(sub_type, filters, ecserver_pb2.SEARCH_PERSONAL_MODELS, timeout_seconds, limit)


@mcp.tool()
def add_performance_component(
        project_path: str,
        component_uuid: str,
        position: dict,
        timeout_seconds: int = 120,
) -> dict[str, Any]:
    """按指定坐标新增性能模型器件（component_uuid 取自 get_current_workspace_summary），只放置不设属性。

    用法："把性能器件 <uuid> 放到 (100,200)"

    component_uuid 必须是 get_current_workspace_summary 接口返回的性能模型的 uuid，
    不能假定等于 MMS 的 original_uuid。坐标会吸附到网格。只放置器件、不修改器件属性，
    不自动下载模型、不额外设置参数、不自动避让重叠、不返回器件实例名。

    Args:
        project_path: .epp 工程文件绝对路径。
        component_uuid: 性能模型 UUID（非空字符串，从 get_current_workspace_summary 返回获取）。
        position: 场景坐标对象 {"x": 100, "y": 200}（x/y 均为有限数值）。
        timeout_seconds: 最长等待秒数，默认 120。

    Returns:
        gRPC 统一返回结构，成功提示或失败原因在 message 中。
    """
    resolved, err = require_project_path(project_path)
    if err:
        return err
    component_uuid, err = require_uuid(component_uuid, label="component_uuid")
    if err:
        return err
    pos, err = require_position(position)
    if err:
        return err
    return call_grpc(
        ecserver_pb2.ADD_PERFORMANCE_COMPONENT,
        {"project_path": resolved, "component_uuid": component_uuid, "position": pos},
        timeout_seconds,
        max_timeout_seconds=300,
    )


@mcp.tool()
def design_schematic_topology(
        requirement: str,
        project_name: str = "",
        timeout_seconds: int = 600,
) -> dict[str, Any]:
    """用户输入指标来设计电路拓扑（收发组件、滤波器、天线等），自动创建并打开新工程。

    用法："设计一个x波段四通道TR"

    requirement 是自然语言需求描述（非空），可写工作频率、通道数与收发链路指标（增益、噪声系数、移相/衰减精度、输出功率等）。服务端据此生成对应的电路拓扑，在当前工作区创建并打开新工程。

    Args:
        requirement: 自然语言需求描述（非空字符串）。
        project_name: 可选的工程名（不传则由服务端按需求自动命名）。
        timeout_seconds: 最长等待秒数，默认 600（含拓扑生成 + 下载 + 模型库扫描）。

    Returns:
        gRPC 统一返回结构，成功时 details 含 project_name/project_path/schematic_id/
        component_count/net_segment_count/status。
    """
    requirement, err = require_nonempty(requirement, label="requirement")
    if err:
        return err
    payload = {"requirement": requirement}
    if project_name:
        payload["project_name"] = project_name
    return call_grpc(
        ecserver_pb2.DESIGN_SCHEMATIC_TOPOLOGY,
        payload,
        timeout_seconds,
        max_timeout_seconds=600,
    )
