// Pure helpers for the private shelf. No transport or storage dependencies.
const Study = (() => {
  function splitNotes(text) {
    const raw = text.replace(/\r\n?/g, "\n").trim();
    if (!raw || raw.includes("\0") || raw.includes("\ufffd")) throw Error("请输入内容或选择 UTF-8 文本");
    if (raw.length > 40000) throw Error("笔记最多 4 万字符，请分开保存");
    const parts = [];
    for (const paragraph of raw.split(/\n+/)) {
      let chunk = "";
      for (let sentence of paragraph.trim().split(/(?<=[。！？”；])/)) {
        if (chunk && chunk.length + sentence.length > 280) {
          parts.push(chunk);
          chunk = "";
        }
        while (sentence.length > 320) {
          parts.push(sentence.slice(0, 320));
          sentence = sentence.slice(320);
        }
        chunk += sentence;
      }
      if (chunk) parts.push(chunk);
    }
    const unique = [...new Set(parts)];
    if (unique.length > 500) throw Error("分段超过 500 条，请拆分为多份笔记");
    return unique.map((part, i) => ({ section: i + 1, topic: part.slice(0, 20), text: part }));
  }

  function followUp(query) {
    return /^(那|还[有能]|再说|继续|具体呢|它|这个|那个|上述|上面|前面|刚才|其中|为什么|怎么做|几点|在哪|需要什么|有哪些)|呢[?？。]?$/.test(
      query,
    );
  }

  // Supply only previous questions within the same source and privacy settings.
  function resolve(query, turns) {
    if (!turns.length || !followUp(query)) return query;
    const anchor = turns.at(-1).anchor;
    return (anchor + " " + query).slice(-1000);
  }

  function exercises(packs) {
    const questions = [];
    const seen = new Set();
    for (const p of packs)
      for (const f of p.facts) {
        for (const line of f.text.split(/(?<=[。！？；])/)) {
          const text = line.trim();
          if (text.length < 6 || seen.has(text)) continue;
          const match =
            text.match(/[“「《]([^”」》]{2,24})[”」》]/) ||
            text.match(/(?:是|为|叫作|称作|包括|位于|前往|[:：])([^，。；、！：？\n]{2,28})/) ||
            text.match(/\b(?:[A-Za-z][A-Za-z0-9_-]{1,19}|\d+(?::\d+)?)\b/) ||
            text.match(/[一二三四五六七八九十百]+[个次层步天周月年]/);
          if (!match) continue;
          const answer = (match[1] || match[0]).trim();
          if (!answer || text.length - answer.length < 4) continue;
          seen.add(text);
          questions.push({
            prompt: text.replaceAll(answer, "____"),
            answer,
            text,
            source: p.title + " · v" + p.version + " · 第 " + f.section + " 段",
          });
        }
      }
    for (let i = questions.length - 1; i > 0; i--) {
      const j = Math.floor(Math.random() * (i + 1));
      [questions[i], questions[j]] = [questions[j], questions[i]];
    }
    return questions.slice(0, 10);
  }
  function normalize(s) {
    return s.normalize("NFKC").toLowerCase().replace(/\s/g, "");
  }
  return { splitNotes, followUp, resolve, exercises, normalize };
})();
