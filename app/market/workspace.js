// Per-account preferences never contain source text or the user's queries.
function preferences() {
  return JSON.parse(localStorage.getItem("tju-work:" + state.me.id) || '{"cart":[],"stars":[],"usage":{}}');
}
function savePrefs(data) {
  localStorage.setItem("tju-work:" + state.me.id, JSON.stringify(data));
}
function toggleItem(group, id) {
  const pref = preferences(),
    ids = pref[group];
  pref[group] = ids.includes(id) ? ids.filter((x) => x !== id) : [...ids, id];
  savePrefs(pref);
  render(tab);
}
function useKey(hit) {
  return [hit.pack_id, hit.version, hit.index].join(":");
}
function strength(item, now = Date.now()) {
  if (!item) return 0;
  return Math.round(
    100 * (1 - Math.exp(-item.count / 3)) * Math.pow(0.5, Math.max(0, now - item.time) / 2592000000),
  );
}
function learn(hits) {
  const pref = preferences();
  for (const hit of hits) {
    const key = useKey(hit),
      old = pref.usage[key];
    pref.usage[key] = { time: Date.now(), count: 1 + (old?.count || 0) };
  }
  savePrefs(pref);
}
function groupFacts(packs) {
  const groups = new Map(),
    claims = new Map(),
    usage = preferences().usage;
  for (const pack of packs)
    pack.facts.forEach((fact, index) => {
      const key = Study.normalize(fact.text),
        hit = { pack_id: pack.id, version: pack.version, index };
      const group = groups.get(key) || { text: fact.text, refs: [], importance: 0, edges: [] };
      group.refs.push({ hit, label: pack.title + " · v" + pack.version + " · 第 " + fact.section + " 段" });
      group.importance = Math.max(group.importance, strength(usage[useKey(hit)]));
      if (groups.has(key)) return;
      groups.set(key, group);
      for (const line of fact.text.split(/[。！？；\n]/)) {
        const m = line.trim().match(/^(.{1,28}?)(包括|包含|属于|位于|分为|称为|是|为|[:：])(.{1,100})$/);
        if (!m) continue;
        const subject = m[1].trim(),
          predicate = m[2],
          value = m[3].trim().replace(/[“”]/g, "");
        if (!subject || !value) continue;
        const multiple = /包括|包含|分为/.test(predicate);
        for (const obj of multiple ? value.split(/[、，,和]/) : [value]) {
          if (obj.trim()) group.edges.push([subject, predicate, obj.trim()]);
        }
        if (!multiple) {
          const id = Study.normalize(subject) + "|" + predicate.replace(/[是为:：]/, "=");
          const list = claims.get(id) || new Map();
          const entries = list.get(Study.normalize(value)) || [];
          entries.push(group);
          list.set(Study.normalize(value), entries);
          claims.set(id, list);
        }
      }
      if (!group.edges.length) group.edges.push([pack.title, "摘录", fact.topic || fact.text.slice(0, 18)]);
    });
  for (const values of claims.values())
    if (values.size > 1) for (const entries of values.values()) for (const g of entries) g.conflict = true;
  return [...groups.values()].sort(
    (a, b) => Number(!!b.conflict) - Number(!!a.conflict) || b.importance - a.importance,
  );
}

function atlas(packs) {
  const groups = groupFacts(packs),
    adj = new Map(),
    view = box("stack");
  function link(a, b, p, g) {
    if (!adj.has(a)) adj.set(a, []);
    adj.get(a).push({ b, p, g });
  }
  for (const g of groups)
    for (const [a, p, b] of g.edges) {
      link(a, b, p + " →", g);
      link(b, a, "← " + p, g);
    }
  const conflicts = groups.filter((g) => g.conflict);
  view.append(
    box(
      "spread",
      node("h2", "记忆图谱"),
      button(
        "清除学习偏好",
        () => {
          const d = preferences();
          d.usage = {};
          savePrefs(d);
          render(6);
        },
        "soft",
      ),
    ),
    node(
      "p",
      groups.length +
        " 条独立记忆 · 合并 " +
        (packs.reduce((n, p) => n + p.facts.length, 0) - groups.length) +
        " 条重复 · " +
        conflicts.length +
        " 条待核对。重要度按命中强化，每 30 天衰减一半，保留原文。",
    ),
  );
  if (!groups.length) {
    view.append(button("去启用资料", () => render(1)));
    return view;
  }
  const graph = box("network"),
    details = box("stack panel"),
    search = node("input"),
    picker = node("select");
  search.placeholder = "搜索知识节点";
  picker.setAttribute("aria-label", "知识节点");
  const concepts = [...adj.keys()].sort((a, b) => adj.get(b).length - adj.get(a).length);
  function row(g) {
    return box(
      "stack panel",
      node("small", (g.conflict ? "可能冲突 · " : "") + "重要度 " + g.importance + " / 100"),
      node("div", g.text),
      node("small", g.refs.map((r) => r.label).join(" ｜ ")),
    );
  }
  function focus(term) {
    picker.value = term;
    graph.replaceChildren();
    details.replaceChildren();
    if (!term) {
      details.append(node("p", "没有匹配的节点"));
      return;
    }
    const edges = adj.get(term),
      near = [...new Set(edges.map((e) => e.b))].slice(0, 6);
    const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
    svg.setAttribute("viewBox", "0 0 100 100");
    svg.setAttribute("preserveAspectRatio", "none");
    graph.append(svg);
    function point(text, x, y, center) {
      const b = button(
        text,
        () => {
          search.value = "";
          filter(text);
        },
        center ? "" : "soft",
      );
      b.title = text;
      b.style.left = x + "%";
      b.style.top = y + "%";
      graph.append(b);
    }
    near.forEach((text, i) => {
      const angle = (2 * Math.PI * i) / near.length - Math.PI / 2,
        x = 50 + 37 * Math.cos(angle),
        y = 50 + 36 * Math.sin(angle);
      const line = document.createElementNS(svg.namespaceURI, "line");
      for (const [k, v] of Object.entries({
        x1: 50,
        y1: 50,
        x2: x,
        y2: y,
        stroke: "#78ad9b",
        "stroke-width": 0.45,
      }))
        line.setAttribute(k, v);
      svg.append(line);
      point(text, x, y, false);
    });
    point(term, 50, 50, true);
    details.append(
      box(
        "spread",
        node("h3", term),
        button("围绕节点提问", () => {
          render(2);
          const field = document.querySelector("[name=query]");
          field.value = term + "是什么？";
          field.focus();
        }),
      ),
      node("small", "点击相邻节点展开 · 最多绘制六个邻居"),
    );
    for (const e of edges) details.append(node("b", term + " " + e.p + " " + e.b), row(e.g));
  }
  function filter(target) {
    const list = concepts.filter((x) => Study.normalize(x).includes(Study.normalize(search.value)));
    picker.replaceChildren(...list.map((x) => node("option", x)));
    focus(target || list[0]);
  }
  search.oninput = () => filter();
  picker.onchange = () => focus(picker.value);
  view.append(box("two", box("stack panel", search, picker, graph), details));
  const all = node("details");
  all.append(node("summary", "核对冲突与全部出处"));
  let offset = 0;
  const more = button("加载更多", show, "soft");
  function show() {
    more.remove();
    for (const g of groups.slice(offset, offset + 30)) all.append(row(g));
    offset += 30;
    if (offset < groups.length) all.append(more);
  }
  show();
  view.append(all);
  filter();
  return view;
}
function reportPack(p) {
  const reason = node("textarea");
  reason.maxLength = 240;
  reason.placeholder = "说明需要管理员核查的问题";
  dialog(
    "举报商品",
    box(
      "stack",
      node("b", p.title),
      reason,
      button("提交举报", async () => {
        if (!reason.value.trim()) throw Error("请填写举报理由");
        await api("/packs/" + p.id + "/report", { reason: reason.value }, "PUT");
        $("modal").close();
        message("已提交审核");
      }),
    ),
  );
}
function shopActions(p, n) {
  const d = preferences(),
    row = box("row", node("small", "已售 " + p.sold));
  if (!p.mine) {
    row.append(button(d.stars.includes(p.id) ? "取消收藏" : "收藏", () => toggleItem("stars", p.id), "soft"));
    if (!p.owned)
      row.append(
        button(d.cart.includes(p.id) ? "移出购物车" : "加入购物车", () => toggleItem("cart", p.id), "soft"),
      );
    row.append(button("举报", () => reportPack(p), "flat"));
  }
  n.append(row);
}
function basket() {
  const d = preferences(),
    view = box("stack"),
    available = state.packs.filter((p) => p.listed);
  for (const [key, label] of [
    ["cart", "购物车"],
    ["stars", "我的收藏"],
  ]) {
    const list = available.filter((p) => d[key].includes(p.id) && (key !== "cart" || (!p.mine && !p.owned)));
    const unavailable = d[key].filter((id) => !list.some((p) => p.id === id));
    view.append(
      node(
        "h2",
        label +
          " · " +
          list.length +
          (key === "cart" ? " / 合计 " + list.reduce((s, p) => s + p.price, 0) + " 积分" : ""),
      ),
    );
    if (key === "cart") view.append(node("small", "按当前价格逐单确认支付。收藏与购物车只保存在此浏览器。"));
    if (unavailable.length)
      view.append(
        button(
          "清理失效记录 " + unavailable.length,
          () => {
            d[key] = list.map((p) => p.id);
            savePrefs(d);
            render(7);
          },
          "soft",
        ),
      );
    view.append(box("grid", ...list.map(card)));
  }
  view.append(button("返回商城", () => render(0), "soft"));
  return view;
}
function stats(values) {
  return box(
    "metrics",
    ...Object.entries(values).map(([key, value]) =>
      box("panel stack", node("small", key), node("h2", value)),
    ),
  );
}
async function adminPanel(view) {
  const data = await api("/admin");
  if (tab !== 8 || !state.me.admin) return;
  view.append(
    stats({
      账号: data.members.length,
      在售: data.packs.filter((p) => p.listed).length,
      在售知识条数: data.packs.reduce((n, p) => n + (p.listed ? p.count : 0), 0),
      订单: data.orders,
      累计积分: data.credits,
    }),
  );
  function action(label, path, blocked) {
    return button(
      label,
      async () => {
        await api("/admin/" + path, { blocked }, "PUT");
        await refresh(8);
      },
      "soft",
    );
  }
  view.append(node("h2", "上架审核与举报"));
  for (const p of data.packs.sort((a, b) => b.flags.length - a.flags.length)) {
    const path = "packs/" + p.id + "?version=" + p.version;
    const row = box("row");
    if (!p.held) row.append(action("暂停销售", path, true));
    if (p.held || p.flags.length) row.append(action(p.held ? "解除暂停并结案" : "驳回举报", path, false));
    view.append(
      box(
        "panel stack",
        node("h3", p.title + " · " + p.author + " · v" + p.version),
        node("p", p.description),
        ...p.flags.map((x) => node("blockquote", "举报 · " + x)),
        row,
      ),
    );
  }
  view.append(node("h2", "账号管理"));
  for (const m of data.members)
    if (m.id !== state.me.id)
      view.append(
        box(
          "spread panel",
          node("b", m.name),
          action(m.disabled ? "恢复账号" : "停用账号", "members/" + m.id, !m.disabled),
        ),
      );
}
function expandTerms(query) {
  for (const [a, b] of [
    ["丢了", "遗失"],
    ["借书", "借阅"],
    ["开馆", "开放时间"],
    ["口令", "暗号"],
    ["断网", "网络故障"],
    ["饭堂", "食堂"],
    ["握手", "建立连接"],
    ["域名解析", "DNS"],
  ]) {
    if (query.includes(a)) return query.replace(a, b);
    if (query.includes(b)) return query.replace(b, a);
  }
  return query;
}
