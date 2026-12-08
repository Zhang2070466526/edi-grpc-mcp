"""LASPCEM .sem 工程 setup 参数提取 — 从二进制工程文件读当前求解设置。

.sem 是 LASPCEM 的自定义二进制格式。setup 记录形态（实测）：
    key_len(4) + key + 类型(4) + 0x18(4) + 长度(4) + 值
值类型：0/1/2 = 字符串，3 = 布尔，4 = double。

⚠️ double 记录里**不含 8 字节数值**：key 之后是 `04 00 00 00 | 18 00 00 00 | ff ff ff ff |
ff ff ff 7f | <引用序号:4字节>`，数值本体存在文件别处、无法按记录偏移定位（实测
RangeStart/RangeEnd/RangeStep 的引用序号为 92/91/93）。所以这类键一律返回 None 并列入
unresolved_double_keys —— 早前按 string 布局硬解 double 会解出 1.9e-312 这类次正规垃圾。
需要真实扫频请以 GUI 里的 setup 为准。
"""

from __future__ import annotations

import bisect
import re
from pathlib import Path
from typing import Any

#: 求解设置参数名（与录制脚本 cem.EditSolution 的键对齐，含嵌套子键）
_SETUP_KEYS: tuple[str, ...] = (
    # General
    "Algorithm", "Enabled", "SolutionMode", "Composite", "SweepType", "SaveFields",
    "MaxSolutions", "ErrorTolerance", "FrequencySweeps", "RangeCount",
    "RangeEnd", "RangeStart", "RangeStep", "RangeType",
    # Mesh
    "MaxInitialMeshSize", "UseWavelengthInDielectric", "SolutionFrequency",
    "FrequencyList", "Frequency", "MaxDelta", "MaxNumberOfPass", "AdaptiveMesh",
    "ReturnToInitialMesh", "MeshGrowthPerPassByPercentage", "MinimumNumberOfPasses",
    "MinimumConvergedPasses", "Verbose", "AspectRatioValue", "AspectRatio",
    "AUXMeshOption", "AdaptEstimator", "FastAdaptionForLargeProblems", "MeshTollerance",
    "MeshAlgorithm", "OpenSurfaceMeshClean", "OpenSurfaceMeshCleanType",
    "SurfaceMeshCleanTolerance", "MinInitialMeshSize", "SurfaceGradation",
    "VolumeGradation", "ProximityFeature", "GeometryAdaptive", "MeshIntersection",
    "ParallelAdaption",
    # Advance
    "OrderOfBasisFunctions", "SolutionOptionsType", "NumbersOfDomains",
    "RelativeTolerance", "SolverPrecision", "SolverBLRCompression",
    "ApproximationAccuracy", "ThermalRelated", "TemperatureFile", "TemperatureUnit",
    "ThermalLengthUnit", "Deformation", "DeformFile", "DeformLengthUnit",
    "CopyDataFromOtherResults",
    # Parallel
    "NumberOfProcesses", "NumberOfThreadsPerProcess", "MaxMemoryPerProcess(MB)",
    "SolverPercentageMemory(%)", "SolverRHSBlockSize", "ApplyOutOfCore",
    "RequestNodeNumber", "ClusterSetup",
)

#: 值类型是 double 但记录内无数值的哨兵（read_setup_report 会把它转成 None + unresolved）
_UNRESOLVED = object()

#: 字符串值长度上限（容纳长路径；超过视为解析错位）
_MAX_STR = 4096

#: 变量名形态（允许 R_TSV / L1 / xsub.y 这类；长度上限 64，防止把二进制噪声当名字）
_IDENT_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_.]{0,63}$")

#: 解名称形态：算法前缀白名单 + 序号，前后不许紧邻标识符字符（避免命中 XFEM_1、FEM_12a 这类）
_SOLUTION_RE = re.compile(rb"(?<![A-Za-z0-9_])(FEM|MoM|FDTD|PO)_([0-9]{1,4})(?![0-9A-Za-z_])")

#: setup 名形态：`Setup1` / `Setup1(FEM)` / `Setup_20261106_151752(MoM)`
#: 实测：从 .aedt 刚导入时叫 `Setup1`，求解后工程里存成 `Setup1(FEM)`（算法在括号里）。
#: 传错名字 ⇒ cem.FEMAnalyze 静默空转（3s 返回、无 mpiexec/phofem、无新解）。
_SETUP_RE = re.compile(rb"(?<![A-Za-z0-9_])(Setup[0-9_][A-Za-z0-9_]*(?:\([A-Za-z]+\))?)(?![A-Za-z0-9_])")


def _find_key_positions(data: bytes, key: str) -> list[int]:
    """找 key 带 4 字节长度前缀的所有出现位置。

    必须校验前缀，否则短键会命中长键的子串（如 "Frequency" 命中 "SolutionFrequency"、
    "FrequencyList"），把邻居的值当成本键的值。
    """
    kb = key.encode()
    prefix = len(kb).to_bytes(4, "little")
    out: list[int] = []
    idx = 0
    while True:
        pos = data.find(kb, idx)
        if pos < 0:
            return out
        if pos >= 4 and data[pos - 4:pos] == prefix:
            out.append(pos)
        idx = pos + 1


def _extract_value(data: bytes, key: str) -> Any:
    """在 data 里找 key，按「类型 + 0x18 + 长度 + 值」取值。

    Returns:
        字符串 / 布尔值；值类型是 double 时返回 _UNRESOLVED；键不存在返回 None。
    """
    for pos in _find_key_positions(data, key):
        p = pos + len(key)
        if p + 12 > len(data):
            continue
        vtype = int.from_bytes(data[p:p + 4], "little")
        vlen = int.from_bytes(data[p + 8:p + 12], "little")
        if vtype in (0, 1, 2):  # 字符串 / 数值存成字符串
            if not (0 < vlen < _MAX_STR) or p + 12 + vlen > len(data):
                continue
            return data[p + 12:p + 12 + vlen].decode("utf-8", "replace")
        if vtype == 3:  # 布尔
            if p + 16 > len(data):
                continue
            return data[p + 12:p + 16] == b"\x01\x00\x00\x00"
        if vtype == 4:  # double：记录内只有引用序号，无数值
            return _UNRESOLVED
    return None


def read_setup_report(sem_path: str) -> dict[str, Any]:
    """读取 .sem 的求解设置：可解析参数 + 未解出的 double 键清单。

    Returns:
        {"setup": {...}, "unresolved_double_keys": [...], "count": N, "resolved_count": M}
        setup 里 double 键的值固定为 None。
    """
    data = Path(sem_path).read_bytes()
    setup: dict[str, Any] = {}
    unresolved: list[str] = []
    for key in _SETUP_KEYS:
        v = _extract_value(data, key)
        if v is _UNRESOLVED:
            # 不再塞 `key: None`：这些键在 .sem 里只有引用序号，永远为 null，
            # 留在 setup 里只会让消费方以为"能取到但当前为空"。只记进 unresolved_double_keys。
            unresolved.append(key)
        elif v is not None:
            setup[key] = v
    return {
        "setup": setup,
        "unresolved_double_keys": unresolved,
        "count": len(_SETUP_KEYS),          # 尝试解析的键总数
        "resolved_count": len(setup),       # 真正取到值的键数
    }


def read_setup_params(sem_path: str) -> dict[str, Any]:
    """读取 .sem 工程里已配置的求解设置参数（已知键的子集；double 键为 None）。"""
    return read_setup_report(sem_path)["setup"]


def _finished_solver_log(sem_path: str) -> str:
    """结果目录里「已跑完」的求解日志路径（尾部含 `successfully finished`），没有则空串。

    实测：CPWG-3 求解完成后顶层 `.sem` 里**没有** `SolutionId`，
    但 `<stem>/1_Result/Design_FEM.log` 末尾是 `Job is successfully finished !`。
    """
    p = Path(sem_path)
    base = p.with_suffix("") if p.suffix.lower() == ".sem" else p
    if not base.is_dir():
        return ""
    for log in sorted(base.rglob("Design_*.log")):
        try:
            with log.open("rb") as fh:
                fh.seek(0, 2)
                fh.seek(max(0, fh.tell() - 20000))
                tail = fh.read()
        except OSError:
            continue
        if b"successfully finished" in tail.lower():
            return str(log)
    return ""


def is_solved(sem_path: str) -> bool:
    """工程是否已求解过。两个判据**取或**，单用任一个都会误判：

    * 顶层 `.sem` 含 `SolutionId`（Horn / LPF 这类旧格式）；
    * 结果目录里有跑完的求解日志（`<stem>/**/Design_*.log` 尾部 `successfully finished`）——
      CPWG-3 求解后 `.sem` 从 342 KB 涨到 7.6 MB，里面**根本没有** `SolutionId` 字样，
      只看字节会把「刚算完」判成「没解」，进而误报 `SOLVE_NOT_SAVED`。

    ⚠️ 不能用 `detect_solution_names()` 当判据：未求解工程的 `.sem` 里也可能残留
    `FEM_1/FEM_2` 明文（见 `test_export_unsolved_with_stale_ids_still_requires_solve`）。
    """
    if b"SolutionId" in Path(sem_path).read_bytes():
        return True
    return bool(_finished_solver_log(sem_path))


def extract_design_variables(sem_path: str) -> list[str]:
    """提取 .sem 里的设计/扫参变量名（去重保序）。

    两种记录布局都认（实测）：
      * 新布局（TSV_SL 等）：`VariableName` +4B 类型 +4B 记录长 +4B 字符串长 + 名字
      * 旧布局（CPW_SL 等）：`Variable` +4B 类型 +4B ? +4B 字符串长 + 名字

    只覆盖名字以明文串存的记录；纯数值型（无名字串）取不到。读不到返回空列表。
    """
    data = Path(sem_path).read_bytes()

    def _scan(key: str, len_off: int) -> list[str]:
        """按 key 在 data 里扫出变量名列表（去重、只收合法标识符）。"""
        found: list[str] = []
        for pos in _find_key_positions(data, key):
            q = pos + len(key)
            if q + len_off + 4 > len(data):
                continue
            vlen = int.from_bytes(data[q + len_off:q + len_off + 4], "little")
            start = q + len_off + 4
            if not (0 < vlen < _MAX_STR) or start + vlen > len(data):
                continue
            name = data[start:start + vlen].decode("utf-8", "replace")
            if name and _IDENT_RE.match(name) and name not in found:
                found.append(name)
        return found

    names = _scan("VariableName", 8)      # +4 类型 +4 记录长，再取 4B 长度
    if names:
        return names
    return _scan("Variable", 8)            # 旧布局兜底


def detect_port_count(sem_path: str) -> int:
    """推断工程端口数：优先看同目录已有的 Touchstone（`x.s2p` ⇒ 2 端口），否则默认 2。

    `.sem` 里没有可靠的端口计数标记（实测 BGA 工程里 `WavePort/LumpedPort` 都是 0 次），
    而导出产物后缀是最可靠的事实来源。建报告时用端口数生成 `Quantity` 列表：
    写死 2 端口会让四端口模型静默少画线。
    """
    p = Path(sem_path)
    best = 0
    try:
        for f in p.parent.glob(f"{p.stem}.s*p"):
            m = re.fullmatch(r"\.s(\d+)p", f.suffix, re.IGNORECASE)
            if m:
                best = max(best, int(m.group(1)))
    except OSError:
        pass
    return best or 2


def detect_solution_names(sem_path: str) -> list[str]:
    """返回 .sem 里的解名称候选（算法前缀白名单，按序号升序去重）。

    只认 `FEM_/MoM_/FDTD_/PO_<序号>`：不加白名单时，二进制里 `A_7`、`Q_0`、`x_7`、
    `ParametricSetup_20260713` 都会命中，按字母序取首个会拿到 `A_7` 这种噪声（实测）。
    ⚠️ 与录制脚本 analys.py 的 `'Solution Name': 'FEM_Setup1'` 冲突（.sem 里没有该字面量），
    谁才是 report/ExportSnpFile 认的解名尚未实测确认；调用方应把候选一并回传，别静默当真。
    读不到返回空列表。
    """
    data = Path(sem_path).read_bytes()
    found: set[tuple[int, str]] = set()
    for m in _SOLUTION_RE.finditer(data):
        found.add((int(m.group(2)), m.group(1).decode("ascii")))
    return [f"{algo}_{idx}" for idx, algo in sorted(found)]


def detect_solution_name(sem_path: str) -> str:
    """探测 .sem 里的解名称：取序号最大的候选（= 最近一次求解）。找不到返回空串。

    实测：同一 setup 每次 FEMAnalyze 都会新增一个序号（CPW_SL 工程求解两次后
    .sem 里同时有 FEM_1、FEM_2）。
    """
    names = detect_solution_names(sem_path)
    return names[-1] if names else ""


def detect_setup_names(sem_path: str) -> list[str]:
    """返回 .sem 里的 setup 名候选（可能带 `(算法)` 后缀），带括号的、出现次数多的排前面。

    实测：CPW_SL 工程求解后 .sem 里 `Setup1(FEM)` 出现 67 次，裸 `Setup1` 只有 3 次（且都是
    `Setup1(FEM)` 的子串）⇒ 直接传 `Setup1` 给 cem.FEMAnalyze 会找不到 setup、静默空转。

    名字不叫 `Setup*` 的工程（实测 `RF` / `S11`）在 `.sem` 里没有可锚定的字面量形态，
    此时回落到结果目录的 `1_Result/RecordID.log`（求解后由 LASPCEM 写入，
    格式 `<setup>:*:<算法>:*:<序号>`，如 `RF:*:FEM:*:1`）。
    """
    data = Path(sem_path).read_bytes()
    counts: dict[str, int] = {}
    for m in _SETUP_RE.finditer(data):
        name = m.group(1).decode("ascii", "ignore")
        counts[name] = counts.get(name, 0) + 1
    names = [n for n, _ in sorted(counts.items(), key=lambda kv: ("(" in kv[0], kv[1]), reverse=True)]
    if names:
        return names
    rec = record_id_setup(sem_path)
    return [rec] if rec else []


def record_id_setup(sem_path: str) -> str:
    """从 `<stem>/1_Result/RecordID.log` 取 setup 名（求解后才有），读不到返回空串。

    实测格式：`RF:*:FEM:*:1` —— 第一段 setup 名、第三段算法。未求解的工程没有这个文件。
    """
    p = Path(sem_path)
    base = p.with_suffix("") if p.suffix.lower() == ".sem" else p
    try:
        text = (base / "1_Result" / "RecordID.log").read_text(encoding="utf-8", errors="replace")
    except OSError:
        return ""
    parts = text.strip().split(":")
    name = parts[0].strip() if parts else ""
    return name if _IDENT_RE.match(name) else ""


#: .aedt 里的块起始：`$begin '<名字>'`
_AEDT_BEGIN_RE = re.compile(r"\$begin\s+'(?P<name>[^']+)'")

#: setup 块的判别锚点（HFSS 的 SolveSetups 布局里每个 setup 都有）
_AEDT_SETUP_ANCHOR_RE = re.compile(r"SetupType\s*=")


def detect_setup_names_from_aedt(aedt_path: str) -> list[str]:
    """从源 `.aedt` 文本里读 setup 名（导入后 `.sem` 里叫 `RF` 这类非常规名字时最可靠的来源）。

    HFSS 的 SolveSetups 布局：
        $begin 'RF'
            ID=0
            SetupType='HfssDriven'
            $begin 'MeshLink' … $end 'MeshLink'
            $begin 'Sweeps'   … $end 'Sweeps'
        $end 'RF'

    ⚠️ setup 块**不是叶子块**（里面还嵌 MeshLink/Sweeps），所以不能按「块内无 $begin」认。
    做法：以每个 `SetupType=` 为锚点，往上找**最近的、且尚未闭合**的 `$begin` —— 那个名字就是 setup 名。
    """
    try:
        text = Path(aedt_path).read_text(encoding="utf-8", errors="replace")
    except OSError:
        return []
    begins = [(m.start(), m.group("name")) for m in _AEDT_BEGIN_RE.finditer(text)]
    if not begins:
        return []
    starts = [b[0] for b in begins]
    names: list[str] = []
    for m in _AEDT_SETUP_ANCHOR_RE.finditer(text):
        pos = m.start()
        idx = bisect.bisect_right(starts, pos) - 1
        while idx >= 0:
            start, name = begins[idx]
            # 该块必须还没结束（`$end '<名字>'` 第一次出现要在锚点之后）
            if text.find(f"$end '{name}'", start) > pos:
                if name and name not in names:
                    names.append(name)
                break
            idx -= 1
    return names


def read_sweep_info(sem_path: str) -> dict[str, Any]:
    """读该工程的频率扫描概况（求解过才有数据），读不到返回空 dict。

    数据源优先级（都是落盘事实，不需要开 GUI）：
      1. `<stem>/1_Result/Design_POST/Design.net` —— 首行 `S <总点数> <nport> <nport>`，
         之后**只有一个数值的行**就是已完成频点；能给出总点数/已完成/频率范围。
      2. `<stem>/1_Result/samplepoints_*.spt` —— 求解前就有的采样点文件，只能给点数。
    """
    p = Path(sem_path)
    base = p.with_suffix("") if p.suffix.lower() == ".sem" else p
    net = base / "1_Result" / "Design_POST" / "Design.net"
    if net.is_file():
        try:
            lines = net.read_text(encoding="utf-8", errors="replace").splitlines()
        except OSError:
            lines = []
        total, freqs = 0, []
        if lines:
            head = lines[0].split()
            if len(head) >= 2 and head[0].upper() == "S" and head[1].isdigit():
                total = int(head[1])
        for ln in lines[1:]:
            tok = ln.split()
            if len(tok) == 1:
                try:
                    freqs.append(float(tok[0]))
                except ValueError:
                    continue
        if total or freqs:
            done = len(freqs)
            complete = bool(total and done >= total)
            return {
                "sweep_source": "Design_POST/Design.net",
                "sweep_total": total or None,
                "sweep_done": done,
                "sweep_first_mhz": freqs[0] if freqs else None,
                # ⚠️ 只是「最后一个**已完成**频点」，不是扫频上界：跑到一半时它是中间值
                # （实测 ATT0dB 43.3% 时报 12800 MHz，而上限是 30000）。
                "sweep_last_completed_mhz": freqs[-1] if freqs else None,
                # 只有跑满才能确定上界；没跑满一律 None，别用已完成点冒充
                "sweep_end_mhz": freqs[-1] if (complete and freqs) else None,
                "sweep_range_complete": complete,
            }
    spt = sorted((base / "1_Result").glob("samplepoints_*.spt")) if (base / "1_Result").is_dir() else []
    counts = []
    for f in spt:
        try:
            counts.append(max(0, len(f.read_text(encoding="utf-8", errors="replace").splitlines()) - 1))
        except OSError:
            continue
    if counts:
        return {
            "sweep_source": "1_Result/samplepoints_*.spt",
            "sweep_total": sum(counts),
            "sweep_done": None,
            "sweep_point_counts": counts,
            # 求解前还没有已完成点/上界（.spt 只给点数，给不出频率范围）
            "sweep_last_completed_mhz": None,
            "sweep_end_mhz": None,
            "sweep_range_complete": False,
        }
    return {}


def detect_setup_name(sem_path: str) -> str:
    """探测该传给 cem.FEMAnalyze 的 setup 名。找不到返回空串。

    常规工程返回带算法后缀的那个（`Setup1(FEM)`）；`.sem` 里锚不到 `Setup*` 形态时
    用 `1_Result/RecordID.log` 兜底，此时返回**裸名**（如 `RF`）——`split_setup_name("RF")`
    会按 FEM 处理得到 `FEM_RF`，正是真解名。
    """
    names = detect_setup_names(sem_path)
    return names[0] if names else ""


def split_setup_name(name: str) -> tuple[str, str]:
    """`Setup1(FEM)` → ("Setup1", "FEM")；没有括号时算法按 "FEM" 处理。

    依据实测：GUI 的结果树 / Build Rectangular Plot 对 `Setup1(FEM)` 显示的解名是
    `FEM_Setup1` ⇒ 解名 = 算法 + "_" + setup 基名。
    """
    m = re.fullmatch(r"(?P<base>.+?)\((?P<algo>[A-Za-z]+)\)", (name or "").strip())
    if m:
        return m.group("base"), m.group("algo")
    return (name or "").strip(), "FEM"
