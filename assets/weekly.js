// Ugens udvalg on the front page: shows the texts of this week and, on its day, a poem written
// for that day. weekly.py picks them when the site is built. Without this script the page shows
// the week of the build.
(function () {
  var box = document.querySelector(".weekly-body"), data = document.getElementById("weekly-data"),
    texts = document.getElementById("weekly-texts");
  if (!box || !data || !texts) return;
  data = JSON.parse(data.textContent);
  texts = texts.content;

  function pad(n) { return (n < 10 ? "0" : "") + n; }
  function copy(tag, n) {
    var e = texts.querySelector(tag + '[data-n="' + n + '"]');
    return e && e.cloneNode(true);
  }

  // ISO week: Monday to Sunday, and week 1 is the one with the year's first Thursday
  var now = new Date(), thursday = new Date(Date.UTC(now.getFullYear(), now.getMonth(), now.getDate()));
  thursday.setUTCDate(thursday.getUTCDate() + 3 - (thursday.getUTCDay() + 6) % 7);
  var week = Math.ceil(((thursday - Date.UTC(thursday.getUTCFullYear(), 0, 1)) / 864e5 + 1) / 7);
  var key = thursday.getUTCFullYear() + "-W" + pad(week), picks = data.weeks[key];
  var list = box.querySelector(".further ul");

  if (picks && key !== box.dataset.week) {
    var main = copy("article", picks[0]), old = box.querySelector("article");
    if (old) old.replaceWith(main); else box.prepend(main);
    list.replaceChildren.apply(list, picks.slice(1).map(function (n) { return copy("li", n); }).filter(Boolean));
    document.querySelector(".weekly > .kicker").textContent = "Uge " + week;
    box.dataset.week = key;
  }
  // One poem written for this day; where there are several, another one every year
  var poems = data.days[pad(now.getMonth() + 1) + "-" + pad(now.getDate())] || [];
  var poem = poems.length && copy("li", poems[now.getFullYear() % poems.length]);
  if (poem) list.prepend(poem);
})();
