/* ChargeSpot: small behaviours for the pages (plain JavaScript; only the stations map
   and the QR codes page load a small library from the internet).
   Parts: 1 theme, 2 messages, 3 confirm, 4 auto-submit, 5 scroll, 6 count-up,
   7 countdown, 8 live charging, 9 dashboard, 10 map, 11 location, 12 QR, 13 install,
   14 charge calculator, 15 reminders, 16 live screen, 17 reading options.
   Each part looks for HTML elements with a data-... attribute, so a page only
   needs to add that attribute to use it. */
(function () {
  "use strict";

  var calm = window.matchMedia("(prefers-reduced-motion: reduce)").matches;

  function each(selector, action) {
    document.querySelectorAll(selector).forEach(action);
  }

  function pad(number) {
    return number < 10 ? "0" + number : String(number);
  }

  // 1. Light / dark mode button. The choice is remembered in the browser.
  each("[data-theme-toggle]", function (button) {
    button.addEventListener("click", function () {
      var root = document.documentElement;
      var next = root.getAttribute("data-theme") === "dark" ? "light" : "dark";
      root.setAttribute("data-theme", next);
      try { localStorage.setItem("cs-theme", next); } catch (error) { /* private window */ }
    });
  });

  // 2. Messages (toasts): close button, and success messages hide by themselves.
  each(".toast", function (toast, index) {
    function close() {
      toast.classList.add("leaving");
      setTimeout(function () { toast.remove(); }, 300);
    }
    toast.querySelector(".toast-close").addEventListener("click", close);
    if (toast.classList.contains("success")) {
      setTimeout(close, 6000 + index * 500);
    }
  });

  // 3. Ask before dangerous actions: <form data-confirm="Are you sure?">
  //    and show a small spinner on the pressed button.
  document.addEventListener("submit", function (event) {
    var question = event.target.getAttribute("data-confirm");
    if (question && !window.confirm(question)) {
      event.preventDefault();
      return;
    }
    if (event.submitter) {
      event.submitter.classList.add("is-loading");
    }
  });

  // 4. A select that sends its form as soon as it changes.
  each("[data-autosubmit]", function (select) {
    select.addEventListener("change", function () { select.form.submit(); });
  });

  // 5. Scroll to an important box (for example the booking summary).
  var target = document.querySelector("[data-scroll-here]");
  if (target) {
    target.scrollIntoView({ behavior: calm ? "auto" : "smooth", block: "center" });
  }

  // 6. Numbers that count up from 0 when the page opens.
  function countUp(element) {
    var text = element.textContent.trim();
    var end = parseFloat(text);
    if (isNaN(end) || calm) return;
    var decimals = (text.split(".")[1] || "").length;
    var start = performance.now();
    function frame(now) {
      var progress = Math.min(1, (now - start) / 900);
      var eased = 1 - Math.pow(1 - progress, 3);
      element.textContent = (end * eased).toFixed(decimals);
      if (progress < 1) requestAnimationFrame(frame);
    }
    requestAnimationFrame(frame);
  }
  each("[data-count]", countUp);

  // 7. Countdown clocks: <strong data-countdown="125">. The page reloads at zero,
  //    so the server can apply the rule (open check-in, or cancel a no-show).
  each("[data-countdown]", function (element) {
    var end = Date.now() + parseInt(element.getAttribute("data-countdown"), 10) * 1000;
    function tick() {
      var left = Math.max(0, Math.round((end - Date.now()) / 1000));
      var hours = Math.floor(left / 3600);
      var minutes = Math.floor((left % 3600) / 60);
      var seconds = left % 60;
      element.textContent = (hours ? hours + ":" : "") + pad(minutes) + ":" + pad(seconds);
      if (left === 0) {
        setTimeout(function () { location.reload(); }, 1500);
      } else {
        setTimeout(tick, 1000);
      }
    }
    tick();
  });

  // 8. Live charging: ask the server for new numbers every 2 seconds.
  var charging = document.querySelector("[data-progress-url]");
  if (charging) {
    var update = function () {
      fetch(charging.getAttribute("data-progress-url"), { redirect: "manual" })
        .then(function (response) {
          if (!response.ok) throw new Error("not ok");
          return response.json();
        })
        .then(function (data) {
          if (!data.charging) { location.reload(); return; }   // the session has ended
          charging.style.setProperty("--level", data.level + "%");
          charging.querySelector("[data-level]").textContent = data.level + "%";
          charging.querySelector("[data-energy]").textContent = data.energy;
          charging.querySelector("[data-cost]").textContent = data.cost;
          setTimeout(update, 2000);
        })
        .catch(function () { location.reload(); });
    };
    setTimeout(update, 2000);
  }

  // 9. Admin dashboard: refresh the figures without reloading the page.
  var stats = document.querySelector("[data-live-stats]");
  if (stats) {
    var seconds = parseInt(stats.getAttribute("data-interval"), 10) || 15;
    var note = document.querySelector("[data-updated-text]");
    setInterval(function () {
      fetch(stats.getAttribute("data-live-stats"), { redirect: "manual" })
        .then(function (response) {
          if (!response.ok) { location.reload(); return null; }   // the session expired
          return response.json();
        })
        .then(function (data) {
          if (!data) return;
          Object.keys(data).forEach(function (key) {
            var number = stats.querySelector('[data-stat="' + key + '"]');
            if (number && number.textContent !== String(data[key])) {
              number.textContent = data[key];
              number.classList.remove("bump");
              void number.offsetWidth;   // restart the animation
              number.classList.add("bump");
            }
          });
          if (note) {
            note.textContent = note.getAttribute("data-label") + " " + new Date().toLocaleTimeString();
          }
        });
    }, seconds * 1000);
  }

  // 10. Stations map. Leaflet (a map library) draws the OpenStreetMap pictures.
  //     The stations are read from the station cards under the map.
  //     "load" waits for leaflet.js; without internet the map keeps its message.
  window.addEventListener("load", function () {
    var box = document.querySelector("[data-map]");
    if (!box || !window.L) return;
    box.innerHTML = "";
    var map = L.map(box, { scrollWheelZoom: false });
    L.tileLayer("https://tile.openstreetmap.org/{z}/{x}/{y}.png", {
      maxZoom: 19, attribution: "&copy; OpenStreetMap"
    }).addTo(map);

    var me = [parseFloat(box.getAttribute("data-lat")), parseFloat(box.getAttribute("data-lng"))];
    var points = [me];
    L.marker(me, { icon: L.divIcon({ className: "map-me", html: "<span></span>", iconSize: [18, 18] }) })
      .addTo(map).bindPopup(box.getAttribute("data-me"));

    each(".station-card[data-lat]", function (card) {
      var place = [parseFloat(card.getAttribute("data-lat")), parseFloat(card.getAttribute("data-lng"))];
      var state = card.getAttribute("data-free") === "0" ? "busy" : "free";
      var pin = L.divIcon({ className: "map-pin " + state, html: "<span></span>",
                            iconSize: [26, 26], iconAnchor: [13, 32], popupAnchor: [0, -30] });
      // The popup is built from text (never HTML), so a station name cannot add code
      var popup = document.createElement("div");
      popup.className = "map-popup";
      var name = document.createElement("strong");
      name.textContent = card.querySelector("h3").textContent;
      var free = document.createElement("span");
      free.textContent = card.querySelector(".avail").textContent;
      var link = document.createElement("a");
      link.href = card.href;
      link.textContent = box.getAttribute("data-open");
      popup.append(name, free, link);
      L.marker(place, { icon: pin }).addTo(map).bindPopup(popup);
      points.push(place);
    });
    map.fitBounds(points, { padding: [40, 40], maxZoom: 14 });
  });

  // 11. "Use my real location": the browser asks the user, then the position is sent.
  each("[data-locate]", function (button) {
    button.addEventListener("click", function () {
      var form = document.getElementById(button.getAttribute("data-locate"));
      function failed() {
        button.classList.remove("is-loading");
        window.alert(button.getAttribute("data-error"));
      }
      if (!navigator.geolocation) { failed(); return; }
      button.classList.add("is-loading");
      navigator.geolocation.getCurrentPosition(function (position) {
        form.elements.lat.value = position.coords.latitude.toFixed(5);
        form.elements.lng.value = position.coords.longitude.toFixed(5);
        form.submit();
      }, failed, { enableHighAccuracy: true, timeout: 15000 });
    });
  });

  // 12. QR codes page: draw each code from its link (library: qrcode-generator).
  //     Without internet the box keeps its message and the link under it still works.
  window.addEventListener("load", function () {
    if (!window.qrcode) return;
    each("[data-qr]", function (box) {
      var code = qrcode(0, "M");
      code.addData(box.getAttribute("data-qr"));
      code.make();
      box.innerHTML = code.createSvgTag({ cellSize: 6, margin: 2, scalable: true });
    });
  });
  each("[data-print]", function (button) {
    button.addEventListener("click", function () { window.print(); });
  });

  // 13. Install on the phone like an app. The service worker (sw.js) only works on
  //     localhost or HTTPS. The "Install app" button appears when the browser allows it.
  if ("serviceWorker" in navigator && window.isSecureContext) {
    navigator.serviceWorker.register("/sw.js").catch(function () { /* not important */ });
  }
  var installEvent = null;
  window.addEventListener("beforeinstallprompt", function (event) {
    event.preventDefault();          // show our own button instead of the browser's banner
    installEvent = event;
    each("[data-install]", function (button) { button.hidden = false; });
  });
  each("[data-install]", function (button) {
    button.addEventListener("click", function () {
      if (!installEvent) return;
      installEvent.prompt();
      installEvent = null;
      button.hidden = true;
    });
  });

  // Fill {name} places in a text: fill("Use {n} min", { n: 30 }) -> "Use 30 min"
  function fill(text, values) {
    return text.replace(/\{(\w+)\}/g, function (all, key) {
      return key in values ? values[key] : all;
    });
  }

  // 14. Charge calculator on the booking page: battery now -> battery wanted
  //     = energy needed, charging time, cost, and the booking duration that fits.
  each("[data-calc]", function (box) {
    box.hidden = false;
    var from = box.querySelector("[data-calc-from]");
    var to = box.querySelector("[data-calc-to]");
    var result = box.querySelector("[data-calc-result]");
    var use = box.querySelector("[data-calc-use]");
    var durations = box.getAttribute("data-durations").split(",").map(Number);
    var chosen = null;
    function number(name) { return parseFloat(box.getAttribute("data-" + name)); }
    function text(name) { return box.getAttribute("data-" + name); }

    function update() {
      var now = parseInt(from.value, 10), goal = parseInt(to.value, 10);
      box.querySelector("[data-calc-from-text]").textContent = now + "%";
      box.querySelector("[data-calc-to-text]").textContent = goal + "%";
      if (goal <= now) {
        result.textContent = text("full");
        use.hidden = true;
        return;
      }
      var energy = number("battery") * (goal - now) / 100;          // kWh
      var minutes = Math.ceil(energy / number("power") * 60);        // charging time
      var cost = energy * number("price") + number("service");
      var time = minutes >= 60
        ? fill(text("hours"), { h: Math.floor(minutes / 60), m: minutes % 60 })
        : fill(text("mins"), { n: minutes });
      var message = fill(text("need"), { energy: energy.toFixed(1), time: time,
                                         cost: cost.toFixed(2) + " " + text("currency") });
      // The shortest booking that is long enough (or the longest one)
      chosen = durations.filter(function (d) { return d >= minutes; })[0];
      if (!chosen) {
        chosen = durations[durations.length - 1];
        message += " " + text("long");
      }
      result.textContent = message;
      use.querySelector("span").textContent = fill(text("use"), { n: chosen });
      use.hidden = false;
    }
    from.addEventListener("input", update);
    to.addEventListener("input", update);
    use.addEventListener("click", function () {
      var radio = box.closest("form").querySelector('input[name="minutes"][value="' + chosen + '"]');
      if (radio) { radio.checked = true; radio.focus(); }
    });
    update();
  });

  // 15. Phone reminders. After the driver allows notifications, the site asks the
  //     server every 20 seconds which reminders are due (only while it is open).
  var holder = document.querySelector("[data-reminders]");     // only on driver pages
  var remindersUrl = holder ? holder.getAttribute("data-reminders") : null;
  var canNotify = "Notification" in window && window.isSecureContext;

  function remembered() {
    try { return JSON.parse(localStorage.getItem("cs-reminded") || "[]"); } catch (error) { return []; }
  }
  function showNotification(title, body, url, tag) {
    var options = { body: body, icon: "/static/icon-192.png", tag: tag, data: { url: url } };
    var fallback = function () {
      try {
        var note = new Notification(title, options);
        note.onclick = function () { window.focus(); if (url) location.href = url; };
      } catch (error) { /* this browser only allows notifications from the service worker */ }
    };
    if (navigator.serviceWorker) {
      navigator.serviceWorker.getRegistration().then(function (registration) {
        if (registration) registration.showNotification(title, options); else fallback();
      }).catch(fallback);
    } else {
      fallback();
    }
  }
  function remind(event) {
    var shown = remembered();
    if (shown.indexOf(event.id) !== -1) return;     // each reminder only once
    shown.push(event.id);
    try { localStorage.setItem("cs-reminded", JSON.stringify(shown.slice(-60))); } catch (error) {}
    showNotification(event.title, event.body, event.url, event.id);
  }
  function checkReminders() {
    fetch(remindersUrl, { redirect: "manual" })
      .then(function (response) { return response.ok ? response.json() : null; })
      .then(function (data) {
        if (!data) return;
        data.events.forEach(function (event) {
          if (event["in"] <= 0 && event["in"] > -600) {
            remind(event);                                   // due now (or in the last 10 minutes)
          } else if (event["in"] > 0 && event["in"] <= 20) {
            setTimeout(function () { remind(event); }, event["in"] * 1000);  // due before the next check
          }
        });
      })
      .catch(function () { /* no internet: try again next time */ });
  }
  function startReminders() {
    if (!remindersUrl || startReminders.running) return;
    startReminders.running = true;
    checkReminders();
    setInterval(checkReminders, 20000);
  }
  if (canNotify) {
    if (Notification.permission === "granted") {
      startReminders();
      each("[data-notify-on]", function (line) { line.hidden = false; });
    } else if (Notification.permission === "default") {
      each("[data-notify-box]", function (box) { box.hidden = false; });
    }
  }
  each("[data-notify]", function (button) {
    button.addEventListener("click", function () {
      Notification.requestPermission().then(function (answer) {
        if (answer !== "granted") return;
        each("[data-notify-box]", function (box) { box.hidden = true; });
        each("[data-notify-on]", function (line) { line.hidden = false; });
        showNotification(button.getAttribute("data-title"), button.getAttribute("data-body"),
                         location.pathname, "cs-reminders-on");
        startReminders();
      });
    });
  });

  // 16. Admin live screen: a fresh board every 5 seconds; a charger whose status
  //     changed flashes once. Also a clock and a full screen button.
  var wall = document.querySelector("[data-wall]");
  if (wall) {
    var wallNote = document.querySelector("[data-updated-text]");
    setInterval(function () {
      fetch(wall.getAttribute("data-wall"), { redirect: "manual" })
        .then(function (response) {
          if (!response.ok) { location.reload(); return null; }   // the session expired
          return response.text();
        })
        .then(function (html) {
          if (html === null) return;
          var before = {};
          each("[data-tile]", function (tile) {
            before[tile.getAttribute("data-tile")] = tile.getAttribute("data-state");
          });
          wall.innerHTML = html;          // made by the server from the template (escaped)
          each("[data-tile]", function (tile) {
            var old = before[tile.getAttribute("data-tile")];
            if (old && old !== tile.getAttribute("data-state")) tile.classList.add("changed");
          });
          if (wallNote) {
            wallNote.textContent = wallNote.getAttribute("data-label") + " " + new Date().toLocaleTimeString();
          }
        })
        .catch(function () { /* try again next time */ });
    }, 5000);
  }
  each("[data-clock]", function (clock) {
    function tick() {
      var now = new Date();
      clock.textContent = pad(now.getHours()) + ":" + pad(now.getMinutes()) + ":" + pad(now.getSeconds());
    }
    tick();
    setInterval(tick, 1000);
  });
  each("[data-fullscreen]", function (button) {
    if (!document.documentElement.requestFullscreen) { button.hidden = true; return; }
    button.addEventListener("click", function () {
      if (document.fullscreenElement) document.exitFullscreen();
      else document.documentElement.requestFullscreen();
    });
  });

  // 17. Reading options: text size and high contrast (remembered in the browser).
  var root = document.documentElement;
  function saveOption(key, attribute, value) {
    if (value) root.setAttribute(attribute, value); else root.removeAttribute(attribute);
    try { localStorage.setItem(key, value); } catch (error) {}
  }
  function showSize() {
    each("[data-text-size]", function (button) {
      var on = button.getAttribute("data-text-size") === (root.getAttribute("data-text") || "");
      button.setAttribute("aria-pressed", on ? "true" : "false");
    });
  }
  each("[data-text-size]", function (button) {
    button.addEventListener("click", function () {
      saveOption("cs-text", "data-text", button.getAttribute("data-text-size"));
      showSize();
    });
  });
  showSize();
  each("[data-contrast-toggle]", function (box) {
    box.checked = root.getAttribute("data-contrast") === "high";
    box.addEventListener("change", function () {
      saveOption("cs-contrast", "data-contrast", box.checked ? "high" : "");
    });
  });
  // Close the reading options when the user clicks somewhere else or presses Escape
  document.addEventListener("click", function (event) {
    each("[data-a11y][open]", function (menu) {
      if (!menu.contains(event.target)) menu.removeAttribute("open");
    });
  });
  document.addEventListener("keydown", function (event) {
    if (event.key === "Escape") {
      each("[data-a11y][open]", function (menu) {
        menu.removeAttribute("open");
        menu.querySelector("summary").focus();
      });
    }
  });
})();
