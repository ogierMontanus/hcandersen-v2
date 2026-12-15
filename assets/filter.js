// Filters the list of works. Without this script the page shows the whole list.
(function () {
  var form = document.querySelector(".filter"), status = form.querySelector("[role=status]");
  var fields = ["searchValue", "genre", "theme", "sort", "view"].map(function (n) { return form.elements[n]; })
    .filter(Boolean);
  var view = form.elements.view;
  var lists = Array.from(document.querySelectorAll(".list")).map(function (list) {
    return { list: list, heading: list.previousElementSibling, items: Array.from(list.children).map(function (li, i) {
      var first = li.querySelector("q");
      var parts = Array.from(li.querySelectorAll(".parts a")).map(function (a) { return { a: a, name: plain(a.textContent) }; });
      return { li: li, first: first, parts: parts, order: i, title: +li.dataset.title, themes: li.dataset.themes.split(" "), year: parseInt(li.dataset.year, 10) || 9999,
        names: plain(li.querySelector("a").textContent + " " +
          (li.querySelector(".also") || { textContent: "" }).textContent + " " + (li.dataset.also || "")),
        opening: plain(first ? first.textContent : "") };
    }) };
  });

  // Spellings count as the same: å = aa, æ = ä = ae, ø = ö = oe, no accents or punctuation
  function plain(text) {
    return text.toLowerCase().replace(/å/g, "aa").replace(/[æä]/g, "ae").replace(/[øö]/g, "oe").normalize("NFD")
      .replace(/[\u0300-\u036f]/g, "").replace(/[^\p{L}\p{N}]+/gu, " ").trim();
  }

  // Old links have other parameters too (pageNumber, view) and some older names of themes
  function read() {
    var query = new URLSearchParams(location.search);
    fields.forEach(function (field) {
      var value = query.get(field.name) || "";
      if (field.options) {
        var found = Array.from(field.options).find(function (o) {
          return [o.value].concat((o.dataset.also || "").split(" ")).some(function (v) {
            return v && v.toLowerCase() === value.toLowerCase();
          });
        });
        value = found ? found.value : field.name === "view" ? "" : field.options[0].value;
      }
      field.value = value;
    });
    if (view && !view.value) view.value = standard();
  }

  function write() {
    var query = new URLSearchParams();
    fields.forEach(function (field) {
      if (field === view ? field.value !== standard() : field.value && !(field.options && field.selectedIndex === 0))
        query.set(field.name, field.value);
    });
    history.replaceState(null, "", location.pathname + (String(query) && "?" + query));
  }

  function show() {
    var value = {}, shown = 0, all = 0;
    fields.forEach(function (field) { value[field.name] = field.value; });
    var words = plain(value.searchValue).split(" ").filter(Boolean);
    lists.forEach(function (part) {
      var count = 0, right = !value.genre || part.list.dataset.genre === value.genre;
      part.items.forEach(function (item) {
        function has(text) { return words.every(function (w) { return text.includes(w); }); }
        var byName = has(item.names);
        // Every section title, poem title and first line that holds all the words is shown as a link,
        // also when the title of the work matches as well
        var found = 0;
        item.parts.forEach(function (p) { p.a.hidden = !words.length || !has(p.name); found += !p.a.hidden; });
        var hit = right && (!value.theme || item.themes.includes(value.theme)) &&
          (byName || found > 0 || has(item.names + " " + item.opening));
        item.li.hidden = !hit;
        // Tales always show their first lines; other works when the first line is a reason for the hit
        if (item.first && part.list.dataset.genre !== "tale") item.first.hidden = byName || (found > 0 && !has(item.opening));
        count += hit;
      });
      part.items.slice().sort(function (a, b) {
        // The page itself is sorted by popularity
        return value.sort === "year" ? a.year - b.year || a.title - b.title :
          value.sort === "title" ? a.title - b.title : a.order - b.order;
      }).forEach(function (item) { part.list.append(item.li); });
      part.list.hidden = !count;
      var band = part.list.closest("main > section");
      if (band && band !== form.closest("section")) band.hidden = !count;
      part.list.classList.toggle("grid", value.view === "grid");
      if (part.heading.tagName === "H2") part.heading.hidden = !count;
      shown += count;
      all += part.items.length;
    });
    // Keep the bands alternating white and grey when some of them are hidden
    Array.from(document.querySelectorAll("main > section")).filter(function (s) { return !s.hidden; }).forEach(function (s, i) {
      s.classList.toggle("grey", i % 2 === 1);
      s.classList.toggle("white", i % 2 === 0);
    });
    status.textContent = (shown ? status.dataset.some : status.dataset.none).replace("%1", shown).replace("%2", all);
    form.querySelector("[type=reset]").hidden = shown === all && !words.length;
  }

  // Tales are shown as cards, other works as a list, unless the reader chooses
  function standard() {
    var genre = form.elements.genre ? form.elements.genre.value : lists.length === 1 && lists[0].list.dataset.genre;
    return genre === "tale" ? "grid" : "list";
  }
  form.addEventListener("input", function (e) {
    if (e.target.name === "genre" && !new URLSearchParams(location.search).has("view")) view.value = standard();
    write(); show();
  });
  form.addEventListener("submit", function (e) { e.preventDefault(); });
  form.addEventListener("reset", function () { setTimeout(function () { view.value = standard(); write(); show(); }); });
  addEventListener("popstate", function () { read(); show(); });
  var jump = document.querySelector(".jump");
  if (jump) jump.hidden = true; // the genre menu does the same
  form.hidden = false;
  read();
  show();
  if (location.hash) location.replace(location.hash); // the form has moved the headings
})();
