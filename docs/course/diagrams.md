# 系统设计图

## 1 系统架构与信任边界

```mermaid
flowchart LR
  subgraph B[用户浏览器]
    UI[记忆书架] --> IDB[(IndexedDB)]
    IDB --> R[关键词与 BGE Worker]
    R --> G[知识图谱与学习偏好]
    R -->|私人摘录 L| UI
  end
  subgraph S[现有 FastAPI 服务]
    A[商城鉴权] --> D[(SQL 账号 商品 授权)]
    D --> M[复核版本与段号 M]
    M --> P[来源规划与证据检查]
    P --> C[公开目录与校园检索 C]
    C --> P
  end
  UI -->|登录与交易| A
  R -->|商品引用及按模式选送的问题| A
  P -->|可选 AI| L[生成服务]
  L --> V[引用校验]
  P -->|原文模式| V
  V --> UI
```

## 2 商城 ER 图

```mermaid
erDiagram
    MEMBER ||--o{ LOGIN : authenticates
    MEMBER ||--o| SUSPENSION : restricted
    MEMBER ||--o{ PACK : authors
    MEMBER ||--o{ PURCHASE : buys
    PACK ||--o{ PURCHASE : licenses
    PURCHASE ||--o| REVIEW : receives
    PACK ||--o| PACK_TOPIC : classified
    PACK ||--o| SAMPLE : previews
    PACK ||--o| HOLD : moderated
    MEMBER ||--o{ REPORT : files
    PACK ||--o{ REPORT : involves
    MEMBER {
      string id PK
      string name UK
      string password_hash
      int credits
    }
    PACK {
      string id PK
      string author FK
      int version
      int price
      json facts
      boolean listed
    }
    PURCHASE {
      string id PK
      string buyer FK
      string pack_id FK
      int amount
    }
    REPORT {
      string pack_id PK,FK
      string reporter PK,FK
      string reason
    }
```

订单以买家和商品联合唯一。每个商品仅维护当前版本。浏览器的私人笔记不进入商品表。

## 3 UML 用例图

```mermaid
flowchart LR
  Seller[作者]
  Buyer[学习者]
  Admin[管理员]
  subgraph App[校园知识共享系统]
    P([制作与预览记忆包])
    V([上架、改价与版本更新])
    F([收藏与加入购物车])
    B([确认购买])
    O([校验价格并签发授权])
    Q([书架问答与追问])
    G([核对图谱与自测])
    T([评价与举报])
    M([审核商品和处理举报])
    A([停用或恢复账号])
  end
  Seller --- P
  Seller --- V
  Buyer --- F
  Buyer --- B
  B -.->|«include»| O
  Buyer --- Q
  Buyer --- G
  Buyer --- T
  Admin --- M
  Admin --- A
```

## 4 检索与核验流程

```mermaid
flowchart TD
  Q[问题与用户指定的来源范围] --> R{允许书架检索}
  R -->|是| K[在启用的当前版本检索]
  K --> H{有命中}
  H -->|无且有同义词| T[改写后再查一次]
  T --> L[分离本机和商品引用]
  H -->|其他| L
  L -->|仅本机部分| U[浏览器展示]
  L -->|商品引用| M[校验授权与版本]
  R -->|仅校园| P[在允许范围规划来源]
  M --> P
  P -->|校园| C[工具白名单或公开检索]
  C -->|无结果且可改写| D[最多重查一次]
  D --> E{有可用证据}
  C -->|其他| E
  P -->|仅商城| E
  E -->|无| N[提示补充问题]
  E -->|有| A{开启 AI}
  A -->|是| V[生成及核验引用编号]
  V -->|异常| X[回退原文]
  A -->|否| X
  X --> U
  V -->|通过| U
```
