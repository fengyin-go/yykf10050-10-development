# 合同审查台

本地NLP模型根据合同条款段落判断风险级别与缺失条款，展示判断依据并将模糊条款交给人工复核。

界面使用 Vue 3 + Vite + TypeScript，服务使用 FastAPI（Python）。
两边各自独立启动，前端 dev server 已关掉自动打开页面，启动后按终端打印的地址手工打开。

## 目录结构

```text
.
├── frontend/                 Vue 3 + Vite + TypeScript 前端
│   ├── src/views/WorkbenchView.vue|tsx  全部模块共享工作台
│   ├── src/data/modules.ts              18个业务模块配置
│   ├── src/api/              统一请求封装
│   └── vite.config.ts        dev server 配置（open: false）
├── backend/                  FastAPI（Python） 后端
│   ├── app/routers/resource.py  通用查询/导出/登记/动作接口
│   ├── app/services/<key>.py    每个模块独立领域逻辑
│   ├── app/services/base.py     共享服务骨架
│   └── app/store.py          内存数据仓库与示例数据
├── .gitignore
└── docker-compose.yml
```

## 启动

### 后端

```bash
cd backend
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
./run.sh
```

健康检查：`curl http://127.0.0.1:8000/api/health`

### 前端

```bash
cd frontend
npm ci
npm run dev
```

前端默认监听 `http://127.0.0.1:5173/`，dev server 不会自动打开浏览器，
需要自己访问。`/api` 由 vite 代理到后端 `http://127.0.0.1:8000`。

## 业务模块

| 模块 | 目录 | 业务对象 | 主要字段 |
| --- | --- | --- | --- |
| 合同登记 | `contract` | 合同 | 合同编号、合同名称、签约主体 |
| 条款抽取 | `clause` | 条款 | 条款编号、条款内容、条款分类 |
| 风险模型 | `risk_model` | 风险模型 | 模型版本、训练样本、准确率值 |
| 风险评估 | `risk_result` | 风险评估 | 评估编号、条款编号、风险等级 |
| 人工复核 | `review` | 人工复核 | 复核编号、原评估结果、复核意见 |
| 外部复核委派 | `external_review` | 外部复核委派 | 合同编号、片段编号、片段版本、外部复核员、目标评估编号、风险意见、签字编号 |
| 条款模板 | `template` | 条款模板 | 模板名称、条款分类、标准表述 |
| 缺失条款 | `gap` | 缺失条款 | 合同编号、缺失类型、影响程度 |
| 签约主体 | `party` | 签约主体 | 主体名称、信用等级、历史纠纷 |
| 期限管理 | `deadline` | 期限 | 期限编号、起算日期、截止日期 |
| 修订记录 | `amendment` | 修订记录 | 修订编号、修订内容、修订原因 |
| 关键词库 | `keyword` | 关键词 | 关键词、风险权重、匹配模式 |
| 训练样本 | `train_data` | 训练样本 | 样本编号、条款原文、标注结果 |
| 版本比对 | `compare` | 版本比对 | 比对编号、源版本号、目标版本 |
| 法规库 | `statute` | 法规 | 法规编号、法规名称、发布单位 |
| 纠错反馈 | `feedback` | 纠错 | 纠错编号、原预测项、正确结果 |
| 义务矩阵 | `obligation` | 义务矩阵 | 义务编号、责任主体、义务内容 |
| 违约金条款 | `penalty` | 违约金 | 条款编号、触发条件、计算方式 |
| 历史合同 | `history` | 历史合同 | 合同编号、合同摘要、履行状态 |
| 批量审核 | `batch` | 批量审核 | 批次编号、合同数量、审核进度 |
| 审核报告 | `report` | 审核报告 | 报告编号、合同编号、风险汇总 |

## 约定

- 全部模块共享`frontend/src/views/WorkbenchView.vue|tsx`和一套资源路由。
- 各模块的校验和状态流转位于对应的服务文件中。
- 列表接口统一返回 `{ items, total, page, size }`，动作接口统一返回 `{ ok, message }`。
- 状态流转只允许在 `app/services` 里改，路由层不做业务判断。

## 外部复核委派（按合同 + 片段限定的签字授权）

`external_review` 是独立于通用资源路由的专用流程，服务在
`app/services/external_review.py`，路由在 `app/routers/external_review.py`。

授权与凭据规则：

- **四元组绑定**：委派和签字同时绑定「合同编号 + 片段编号 + 片段版本 + 外部复核员 +
  目标评估编号」，任一项不一致即拒绝；同一四元组只允许一条生效委派。
- **读取范围**：外部复核员经 `GET /api/external_review/scope?reviewer=` 只能看到
  本人名下且生效中的受托片段，不返回内部采用/审计字段；非本人或已回收的访问
  统一报「无权阅览」，不泄露记录存在性。
- **生效与撤权时序**：签字生效与撤权各自占用单调递增序号，资格按先后判断。
  撤权先于签字时在途签字不生效，不存在可恢复的合法签字；签字先生效再撤权时，
  该签字保留且仅可用于绑定的原评估。
- **丢回包 / 重启可恢复且只采用一次**：签字在生效一刻即落库，凭 `request_no`
  幂等——同一请求号重放返回同一份签字凭据，换新请求号重复签被拒。内部确认
  （`.../confirm`）核验合法签字并写入采用记录，重复内部确认只接回原凭据，
  采用记录始终只有一份；确认同时把目标风险评估流转为「已确认」。
- **回收后外部失效**：回收后外部阅览、新签、交接一律拒绝（旧页面同样失效）；
  内部仍可直接从原风险评估确认，不依赖外部再次发送。

接口前缀 `/api/external_review`：

| 角色 | 方法与路径 | 用途 |
| --- | --- | --- |
| 内部 | `GET /ledger` | 全量委派台账（含已回收、已采用） |
| 内部 | `POST /delegations` | 登记并生效一条委派 |
| 内部 | `POST /delegations/{id}/revoke` | 回收（撤权） |
| 内部 | `POST /delegations/{id}/confirm` | 核验合法签字并确认原评估（只采用一次） |
| 外部 | `GET /scope?reviewer=` | 受托片段列表（仅本人、仅生效中） |
| 外部 | `GET /delegations/{id}?reviewer=` | 查看单条受托片段 |
| 外部 | `POST /delegations/{id}/sign` | 按受托意见签字（`request_no` 幂等） |
| 外部 | `POST /delegations/{id}/handover` | 交回已生效签字 |

对应端到端规则测试见 `backend/tests/test_external_review.py`。
