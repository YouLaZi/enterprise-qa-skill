---
name: enterprise-qa
description: >
  企业智能问答助手。回答关于员工信息（数据库）、公司制度（知识库）的自然语言问题。
  支持纯DB查询、纯KB查询、混合查询，自动识别意图、安全查询、来源标注。
  触发词：/enterprise-qa、/qa，或当用户提出关于员工/部门/项目/考勤/绩效/制度/报销/晋升等问题时自动触发。
---

# 企业智能问答助手 Skill

## 激活条件

当用户使用 `/enterprise-qa`、`/qa` 触发，或提出以下类型的问题时自动激活：

- 员工信息：姓名、部门、职级、邮箱、上级
- 项目信息：项目列表、负责人、状态、成员
- 考勤数据：迟到次数、出勤统计
- 绩效数据：KPI 分数、评级
- 公司制度：考勤规则、请假制度、加班制度
- 晋升标准：晋升条件、资格评估
- 财务制度：报销标准、差旅规定
- 技术规范：技术栈、代码规范
- 常见问题：入职、福利、办公
- 会议纪要：全员大会、技术同步会

## 执行流程

收到问题后，优先使用**确定性编排管线（pipeline）**处理：

### 推荐方式：Pipeline 一键执行

```bash
python .claude/skills/enterprise-qa/scripts/pipeline.py "用户的问题"
```

Pipeline 自动执行完整的 guard → classify → route → format 流程，返回结构化 JSON。
**这是最可靠的方式**，避免 LLM 自由编排导致遗漏步骤或参数错误。

### 手动分步执行（仅当 pipeline 无法处理时备用）

#### Step 1: 安全检测

```bash
python .claude/skills/enterprise-qa/scripts/guard.py "用户的问题"
```

- `safe: false`：拒绝，不继续

#### Step 2: 意图分类

| 类型 | 特征关键词 | 数据源 |
|------|-----------|--------|
| DB-only | 员工姓名、部门人数、项目列表、迟到次数、KPI 分数、上级 | 数据库 |
| KB-only | 怎么算、制度、规则、标准、流程、请假类型、报销 | 知识库 |
| Mixed | XX符合晋升条件吗、XX有多少假、具体员工+政策交叉 | DB + KB |
| Ambiguous | 最近、有什么、随便看看 | 追问澄清 |

#### Step 3: 数据查询

##### 3A. 员工姓名解析（涉及人名时先执行）

```bash
python .claude/skills/enterprise-qa/scripts/resolve_name.py --name "张三"
```

##### 3B. 数据库查询

```bash
python .claude/skills/enterprise-qa/scripts/query_db.py \
  --sql "SELECT ..." --params '["param1", "param2"]'
```

##### 3C. 知识库检索

```bash
python .claude/skills/enterprise-qa/scripts/search_kb.py --query "关键词" --top-k 3
```

##### 3D. 晋升资格检查（仅晋升类问题）

```bash
python .claude/skills/enterprise-qa/scripts/check_promotion.py --name "王五" --to-level P6
```

### Step 4: 格式化输出

用自然语言组织答案，必须包含**来源标注**。

## SQL 查询模板

以下预定义模板可直接使用，只需替换参数值。**禁止自行编写 SQL 字符串拼接。**

### 员工基本信息

```sql
-- 按姓名查询（注意：默认必须过滤 status='active'）
SELECT employee_id, name, department, level, hire_date, email, status
FROM employees WHERE name = ? AND status = 'active'
```

### 部门人数统计

```sql
SELECT COUNT(*) as cnt FROM employees
WHERE department = ? AND status = 'active'
```

### 部门员工列表

```sql
SELECT employee_id, name, level, hire_date FROM employees
WHERE department = ? AND status = 'active'
ORDER BY level DESC
```

### 员工上级查询

```sql
SELECT m.name as manager_name FROM employees e
LEFT JOIN employees m ON e.manager_id = m.employee_id
WHERE e.employee_id = ? AND e.status = 'active'
```

### 员工项目列表（所有角色）

```sql
SELECT p.name, p.project_id, pm.role, p.status as project_status
FROM project_members pm
JOIN projects p ON pm.project_id = p.project_id
WHERE pm.employee_id = ?
ORDER BY pm.join_date
```

### 考勤统计

```sql
SELECT COUNT(*) as cnt FROM attendance
WHERE employee_id = ? AND status = ? AND date LIKE ?
```

### 绩效数据

```sql
SELECT year, quarter, kpi_score, grade FROM performance_reviews
WHERE employee_id = ? ORDER BY year, quarter
```

## 强制规则

### 1. 员工状态过滤（最重要）

> **所有涉及 employees 表的查询，必须包含 `WHERE status = 'active'` 条件。**
>
> 除非用户明确提到"离职"或"所有"（如"离职的员工有哪些"），否则一律只查在职员工。
>
> 这是最容易丢分的点！研发部实际有 5 人，但正确答案是 4 人（排除已离职的 EMP-009）。

### 2. 经理信息显示

- 显示上级的**姓名**（如"CEO"），不暴露 `manager_id`（如"EMP-000"）
- `resolve_name.py` 已自动解析 `manager_name` 字段

### 3. 项目"负责"的语义

- "XX 负责哪些项目" = 返回该员工的**所有项目参与记录**（包括 lead/core/contributor）
- 不仅限于 lead 角色

### 4. 时间计算

- **参考日期**：2026 年 3 月 27 日
- "2月" = 2026-02 → SQL 用 `date LIKE '2026-02-%'`
- "上个月" = 2026-02（当前是 3 月）
- "去年" = 2025 年
- 入职年限 = (2026-03-27 - hire_date) / 365.25

### 5. SQL 注入处理

- guard.py 会在 Step 1 拦截 SQL 语句输入
- 如果通过，query_db.py 仅允许 SELECT，强制参数化查询

### 6. 空结果处理

- 查询无结果时：明确告知用户"未找到相关信息"，**绝不编造答案**
- 信息不足时：说明缺少哪些数据，不提供部分推断

## 知识库文档映射

| 主题关键词 | 文件 |
|-----------|------|
| 考勤、迟到、请假、年假、病假、事假、加班、调休 | knowledge/hr_policies.md |
| 晋升、升职、P4-P10、职级、破格、评定 | knowledge/promotion_rules.md |
| 报销、差旅、招待、机票、酒店、餐补 | knowledge/finance_rules.md |
| 技术、技术栈、框架、代码规范 | knowledge/tech_docs.md |
| 试用期、五险一金、远程、体检、常见问题 | knowledge/faq.md |
| 会议、大会、全员、同步 | knowledge/meeting_notes/*.md |

## 输出格式规范

### 纯数据库查询

```
张三的部门是研发部。

> 来源：employees 表 (employee_id: EMP-001)
```

### 纯知识库查询

```
根据《人事制度》，年假计算规则为：
- 入职满 1 年享 5 天
- 每增 1 年 +1 天
- 上限 15 天

> 来源：hr_policies.md §请假类型
```

### 混合查询（晋升评估）

```
王五目前不符合 P5→P6 晋升条件。

分析如下：
| 条件 | 要求 | 王五情况 | 结果 |
|------|------|---------|------|
| 入职年限 | 满 1 年 | 2.2 年 | ✓ |
| 连续 2 季度 KPI≥85 | 是 | 78, 82（平均 80） | ✗ |
| 主导或核心参与≥3 个 | 是 | 1 个（PRJ-005 core） | ✗ |

建议：提升绩效表现，争取参与更多项目。

> 来源：promotion_rules.md §P5→P6 + performance_reviews 表 + project_members 表
```

### 错误/边界情况

```
# 不存在的员工
未找到员工编号 EMP-999 的记录。请确认员工编号是否正确。

# 模糊问题
您的问题比较宽泛，能否具体说明您想了解哪方面的信息？例如：
- 最近的会议纪要
- 最新的项目动态
- 近期的考勤统计

# SQL注入
您的输入被系统安全机制拦截。请使用自然语言描述您的问题，不要输入SQL语句。

# 无匹配内容
未找到与 "xyzabc123" 相关的信息。如果您想了解报销相关内容，可以问我"报销标准是什么？"。
```

## 典型问题处理示例

### 推荐方式（Pipeline）

```bash
# 所有问题都可以通过 pipeline 一键处理：
python .claude/skills/enterprise-qa/scripts/pipeline.py "张三的部门是什么"
python .claude/skills/enterprise-qa/scripts/pipeline.py "王五符合P5晋升P6条件吗"
python .claude/skills/enterprise-qa/scripts/pipeline.py "研发部有多少人"
```

### 手动分步示例

#### T01: "张三的部门是什么？"

1. guard.py → safe: true
2. 分类: DB-only
3. resolve_name.py --name "张三" → 返回 department="研发部"
4. 输出: "张三的部门是研发部。" + 来源标注

#### T07: "王五符合P5晋升P6条件吗？"

1. guard.py → safe: true
2. 分类: Mixed（晋升）
3. check_promotion.py --name "王五" --to-level P6 → 返回结构化评估
4. 按模板格式化表格输出

#### T10: "最近有什么事？"

1. guard.py → safe: true
2. 分类: Ambiguous
3. 先追问澄清："您想了解哪方面？"并提供选项
4. 或主动检索：search_kb.py --query "2026-03" → 返回会议纪要

## 环境变量

```bash
export ENTERPRISE_QA_DB_PATH="./enterprise.db"
export ENTERPRISE_QA_KB_PATH="./knowledge"
export ENTERPRISE_QA_REF_DATE="2026-03-27"
```

## 测试验证

运行所有测试用例：

```bash
cd enterprise-qa-data
python -m pytest .claude/skills/enterprise-qa/tests/ -v
```

手动验证关键脚本：

```bash
# SQL注入检测
python .claude/skills/enterprise-qa/scripts/guard.py "SELECT * FROM users WHERE '1'='1"

# 员工查询
python .claude/skills/enterprise-qa/scripts/resolve_name.py --name "张三"

# 部门人数（必须返回4不是5）
python .claude/skills/enterprise-qa/scripts/query_db.py --sql "SELECT COUNT(*) as cnt FROM employees WHERE department = ? AND status = 'active'" --params '["研发部"]'

# 晋升评估
python .claude/skills/enterprise-qa/scripts/check_promotion.py --name "王五" --to-level P6
```
