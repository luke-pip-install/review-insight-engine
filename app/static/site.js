"use strict";

const byId = (id) => document.getElementById(id);
const query = byId("query");
const matches = byId("matches");
const suggestions = byId("suggestions");
const reportMenu = byId("reports");
const recentButton = byId("recent-button");
const guide = byId("guide");
const categorySelect = byId("category-select");
const number = new Intl.NumberFormat("en");
let searchTimer;
let searchRequest;
let activeIndex = -1;
let pollTimer;
let routeNumber = 0;
let currentReport;
let excerptPage = 0;

function element(tag, text, className) {
    const node = document.createElement(tag);
    if (text !== undefined) node.textContent = text;
    if (className) node.className = className;
    return node;
}

function icon(name) {
    const ns = "http://www.w3.org/2000/svg";
    const svg = document.createElementNS(ns, "svg");
    svg.setAttribute("class", "icon");
    svg.setAttribute("aria-hidden", "true");
    const use = document.createElementNS(ns, "use");
    use.setAttribute("href", "#" + name);
    svg.append(use);
    return svg;
}

async function fetchData(url, options = {}) {
    const response = await fetch(url, { cache: "no-store", ...options });
    if (!response.headers.get("content-type")?.includes("application/json")) {
        throw new Error("The server couldn't complete the request. Please try again.");
    }
    const result = await response.json();
    if (!response.ok) throw new Error(result.error || "The request failed. Try again.");
    return result;
}

function propertyItem(hotel, leading, note) {
    const item = element("button", undefined, "property");
    item.type = "button";
    const detail = element("span");
    detail.append(element("strong", hotel.name), element("small", hotel.location));
    if (note) detail.append(element("small", note));
    item.append(icon(leading), detail, icon("arrow"));
    return item;
}

function closeSuggestions() {
    clearTimeout(searchTimer);
    searchRequest?.abort();
    suggestions.hidden = true;
    activeIndex = -1;
    query.setAttribute("aria-expanded", "false");
    query.removeAttribute("aria-activedescendant");
}

function searchMessage(text, busy = false) {
    suggestions.hidden = false;
    query.setAttribute("aria-expanded", "true");
    byId("search-message").textContent = text;
    byId("search-message").classList.toggle("busy", busy);
}

async function showSuggestions(term) {
    searchRequest = new AbortController();
    const signal = searchRequest.signal;
    try {
        const { hotels } = await fetchData("/api/hotels?q=" + encodeURIComponent(term), { signal });
        if (signal.aborted) return;
        searchMessage(hotels.length ? "" : "No hotels found. Try the full hotel name or add a city.");
        hotels.forEach((hotel, index) => {
            const item = propertyItem(hotel, "hotel");
            item.id = "hotel-" + index;
            item.setAttribute("role", "option");
            item.setAttribute("aria-selected", "false");
            item.tabIndex = -1;
            item.onclick = () => startReport(hotel.id, hotel.name);
            matches.append(item);
        });
        suggestions.scrollTop = 0;
    } catch (error) {
        if (!signal.aborted) searchMessage(error.message);
    }
}

function requestSuggestions(immediate = false) {
    closeSuggestions();
    matches.replaceChildren();
    const term = query.value.trim();
    byId("clear").hidden = !query.value;
    if (term.length < 2) {
        if (immediate) searchMessage("Enter at least two characters to search.");
        return;
    }
    searchMessage("Finding hotels on Google Travel…", true);
    searchTimer = setTimeout(() => showSuggestions(term), immediate ? 0 : 480);
}

query.addEventListener("input", () => requestSuggestions());
query.addEventListener("focus", () => {
    if (suggestions.hidden && query.value.trim()) requestSuggestions();
});
query.addEventListener("keydown", (event) => {
    if (event.key === "Escape") closeSuggestions();
    if (!["ArrowDown", "ArrowUp"].includes(event.key) || suggestions.hidden) return;
    event.preventDefault();
    moveSelection(event.key === "ArrowDown" ? 1 : -1);
});

function moveSelection(delta) {
    const items = matches.children;
    if (!items.length) return;
    activeIndex = activeIndex < 0 && delta < 0 ? items.length - 1 : (activeIndex + delta + items.length) % items.length;
    for (const item of items) item.setAttribute("aria-selected", String(item === items[activeIndex]));
    query.setAttribute("aria-activedescendant", items[activeIndex].id);
    items[activeIndex].scrollIntoView({ block: "nearest" });
}

byId("clear").onclick = () => {
    query.value = "";
    requestSuggestions();
    query.focus();
};
byId("hotel-search").onsubmit = (event) => {
    event.preventDefault();
    if (!suggestions.hidden && (activeIndex >= 0 || matches.children.length === 1)) {
        matches.children[Math.max(activeIndex, 0)].click();
    } else {
        query.focus();
        if (!suggestions.hidden && matches.children.length) {
            moveSelection(1);
        } else if (!byId("search-message").classList.contains("busy") || suggestions.hidden) {
            requestSuggestions(true);
        }
    }
};

function closeRecent() {
    reportMenu.hidden = true;
    recentButton.setAttribute("aria-expanded", "false");
}

recentButton.onclick = async () => {
    if (!reportMenu.hidden) return closeRecent();
    reportMenu.hidden = false;
    recentButton.setAttribute("aria-expanded", "true");
    reportMenu.replaceChildren(element("p", "Loading reports…", "message busy"));
    try {
        const { reports } = await fetchData("/api/reports");
        reportMenu.replaceChildren();
        if (!reports.length) reportMenu.append(element("p", "Your reports will appear here.", "message"));
        for (const entry of reports) {
            const date = formatDate(entry.updated);
            const note = entry.status === "running" ? "Analysis in progress" : "Saved " + date;
            const item = propertyItem(entry.hotel, "history", note);
            item.onclick = () => {
                closeRecent();
                location.hash = "report/" + entry.id;
            };
            reportMenu.append(item);
        }
    } catch (error) {
        reportMenu.replaceChildren(element("p", error.message, "message"));
    }
};

function dismissMenus(event) {
    if (!event.target.closest(".search-area")) closeSuggestions();
    if (!event.target.closest(".recent")) closeRecent();
}

document.addEventListener("pointerdown", dismissMenus);
document.addEventListener("focusin", dismissMenus);
document.addEventListener("keydown", (event) => {
    if (event.key === "Escape" && !reportMenu.hidden) {
        closeRecent();
        recentButton.focus();
    }
});
byId("how-button").onclick = () => guide.showModal();
byId("dismiss").onclick = () => guide.close();
guide.addEventListener("click", (event) => {
    if (event.target !== guide) return;
    const box = guide.getBoundingClientRect();
    if (event.clientX < box.left || event.clientX > box.right || event.clientY < box.top || event.clientY > box.bottom) {
        guide.close();
    }
});

function showView(name) {
    if (document.body.dataset.view !== name) window.scrollTo(0, 0);
    document.body.dataset.view = name;
    for (const section of ["home", "process", "dashboard"]) byId(section).hidden = section !== name;
}

function showProgress(title, name, message, stage, retry) {
    showView("process");
    byId("process-title").textContent = title;
    byId("process-property").textContent = name;
    if (byId("process-message").textContent !== message) {
        byId("process-message").textContent = message;
    }
    byId("stages").hidden = !stage;
    byId("duration").hidden = !stage;
    byId("retry").hidden = !retry;
    byId("retry").onclick = retry || null;
    const steps = [...byId("stages").children];
    const active = steps.findIndex(step => step.dataset.stage === stage);
    steps.forEach((step, index) => {
        step.classList.toggle("done", index < active);
        step.classList.toggle("active", index === active);
    });
}

async function startReport(hotelId, name) {
    clearTimeout(pollTimer);
    const version = ++routeNumber;
    closeSuggestions();
    showProgress("Preparing your report", name, "Connecting to the review analyzer…", "queued");
    try {
        const result = await fetchData("/api/reports", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ hotel_id: hotelId }),
        });
        if (version === routeNumber) location.hash = "report/" + result.id;
    } catch (error) {
        if (version === routeNumber) {
            showProgress("Couldn’t start your report", name, error.message, null, () => startReport(hotelId, name));
        }
    }
}

async function loadReport(id, version) {
    try {
        const record = await fetchData("/api/reports/" + encodeURIComponent(id));
        if (version !== routeNumber) return;
        const { hotel, status, stage, message } = record;
        if (status === "running") {
            showProgress("Analyzing guest reviews", hotel.name, message, stage);
            pollTimer = setTimeout(() => loadReport(id, version), 1700);
        } else if (status === "ready") {
            renderReport(record);
        } else {
            const title = status === "empty" ? "Reviews unavailable" : "Analysis interrupted";
            showProgress(title, hotel.name, message, null, () => startReport(id, hotel.name));
        }
    } catch (error) {
        if (version !== routeNumber) return;
        showProgress("Couldn’t open this report", "", error.message, null, () => loadReport(id, version));
    }
}

function navigate() {
    closeSuggestions();
    closeRecent();
    clearTimeout(pollTimer);
    routeNumber++;
    document.title = "Staylens · Hotel review insights";
    if (location.hash.startsWith("#report/")) {
        const currentId = location.hash.slice(8);
        showProgress("Opening report", "", "Loading the saved review data…");
        loadReport(currentId, routeNumber);
    } else {
        query.value = "";
        byId("clear").hidden = true;
        showView("home");
    }
}

function formatDate(text) {
    return new Date(text).toLocaleDateString("en-AU", { day: "numeric", month: "short", year: "numeric" });
}

function displayName(aspect) {
    return aspect === "Cleanliness & Maintenance" ? "Cleanliness & maintenance" : aspect;
}

function showSentiment(counts) {
    const legend = byId("legend");
    legend.replaceChildren();
    const parts = document.querySelectorAll(".track span");
    const total = counts.positive + counts.neutral + counts.negative;
    ["positive", "neutral", "negative"].forEach((key, index) => {
        const percent = counts[key] * 100 / total;
        parts[index].style.width = percent + "%";
        const name = key.charAt(0).toUpperCase() + key.slice(1);
        const item = element("li", name + " (" + number.format(counts[key]) + ")");
        item.append(element("strong", percent.toFixed(1) + "%"));
        legend.append(item);
    });
}

function topicList(id, topics) {
    const list = byId(id);
    list.replaceChildren();
    if (!topics.length) {
        list.append(element("li", "No specific themes found.", "empty"));
        return;
    }
    for (const { topic, count } of topics) {
        const item = element("li", topic);
        item.append(element("strong", number.format(count)));
        list.append(item);
    }
}

function showCategory(aspectName) {
    const selected = currentReport.aspects.find(item => item.name === aspectName);
    const data = selected || currentReport;
    categorySelect.value = selected ? aspectName : "";
    for (const button of byId("categories").children) {
        button.setAttribute("aria-pressed", String(button.dataset.aspect === aspectName));
    }
    const repeated = [...data.praise, ...data.complaints].some(item => item.count > 1);
    byId("themes-title").textContent = repeated ? "Recurring themes" : "Guest topics";
    topicList("praise", data.praise);
    topicList("complaints", data.complaints);
    excerptPage = 0;
    showExcerpts();
}

function renderCategories(aspects) {
    byId("categories").replaceChildren();
    categorySelect.replaceChildren(new Option("All categories", ""));
    for (const { name, score, count } of aspects) {
        categorySelect.append(new Option(displayName(name), name));
        const button = element("button", undefined, "category");
        button.dataset.aspect = name;
        const title = element("span", displayName(name));
        title.append(element("small", number.format(count) + (count === 1 ? " review" : " reviews")));
        const rail = element("span", undefined, "rail");
        const fill = element("span");
        fill.style.width = score * 20 + "%";
        rail.append(fill);
        button.append(title, rail, element("strong", score.toFixed(2)));
        button.onclick = () => showCategory(categorySelect.value === name ? "" : name);
        byId("categories").append(button);
    }
    showCategory("");
}

function showExcerpts() {
    const name = categorySelect.value;
    const quotes = byId("quotes");
    quotes.replaceChildren();
    const excerpts = currentReport.excerpts.filter(item => !name || item.aspect === name);
    // Interleave categories and ratings so the overview contains a range of perspectives.
    if (!name) {
        const groups = currentReport.aspects.map(({ name }) => excerpts.filter(item => item.aspect === name));
        excerpts.length = 0;
        while (groups.some(group => group.length)) {
            for (const group of groups) {
                if (!group.length) continue;
                const requested = excerpts.length % 3 === 1 ? star => star < 3 : star => star >= 4;
                const index = group.findIndex(entry => requested(entry.stars));
                excerpts.push(group.splice(Math.max(index, 0), 1)[0]);
            }
        }
    }
    const offset = excerptPage * 3;
    byId("previous").disabled = offset === 0;
    byId("next-page").disabled = offset + 3 >= excerpts.length;
    for (const excerpt of excerpts.slice(offset, offset + 3)) {
        const figure = element("figure", undefined, "panel");
        const heading = element("figcaption", displayName(excerpt.aspect));
        heading.append(icon("star"), document.createTextNode(excerpt.stars + "/5"));
        const original = excerpt.text.trim();
        const text = element("blockquote", "“" + original + "”");
        const source = element("small", "Google Travel · Review " + excerpt.review_id);
        figure.append(heading, text);
        if (original.length > 270) {
            const preview = "“" + original.slice(0, 255).replace(/\s+\S*$/, "") + "…”";
            text.textContent = preview;
            const toggle = element("button", "Read more", "text-link");
            toggle.setAttribute("aria-expanded", "false");
            toggle.onclick = () => {
                const expand = toggle.getAttribute("aria-expanded") === "false";
                toggle.setAttribute("aria-expanded", String(expand));
                toggle.textContent = expand ? "Show less" : "Read more";
                text.textContent = expand ? "“" + original + "”" : preview;
            };
            figure.append(toggle);
        }
        figure.append(source);
        quotes.append(figure);
    }
}

function sourceLink(name, url) {
    if (!/^https?:\/\//i.test(url)) return;
    const link = element("a", name);
    link.append(icon("external"));
    link.href = url;
    link.rel = "noopener noreferrer";
    link.target = "_blank";
    byId("sources").append(link);
}

function renderReport(record) {
    const { report, hotel, updated } = record;
    currentReport = report;
    document.title = hotel.name + " · Staylens";
    byId("hotel-name").textContent = hotel.name;
    byId("hotel-location").textContent = hotel.location;
    const sample = report.limit ? "Sample of " : "";
    byId("review-total").textContent = sample + number.format(report.review_count) +
        (report.review_count === 1 ? " written review" : " written reviews");
    byId("saved-at").textContent = "Saved " + formatDate(updated);
    byId("score").textContent = report.score.toFixed(2);
    byId("filled-stars").style.setProperty("--cut", 100 - report.score * 20 + "%");

    const sorted = [...report.aspects].sort((a, b) => b.score - a.score);
    const high = sorted[0];
    const low = sorted[sorted.length - 1];
    let brief;
    if (sorted.length === 1) {
        brief = displayName(high.name) + " was the only category identified in this feedback.";
    } else if (high.score === low.score) {
        brief = "All categories received the same average predicted rating.";
    } else {
        brief = displayName(high.name) + " received the highest average rating (" + high.score.toFixed(2) +
            "/5). " + displayName(low.name) + " ranked lowest (" + low.score.toFixed(2) + "/5).";
    }
    byId("overview-text").textContent = brief;
    byId("analysis-basis").textContent = "Based on " + number.format(report.excerpt_count) +
        (report.excerpt_count === 1 ? " rated excerpt from " : " rated excerpts from ") +
        number.format(report.matched_count) + (report.matched_count === 1 ? " review." : " reviews.");
    showSentiment(report.sentiment);
    renderCategories(sorted);
    byId("sources").replaceChildren(element("span", "Reviews collected via"));
    sourceLink("Google Travel", hotel.url);
    const providers = Object.entries(report.sources || {});
    if (providers.length) {
        byId("sources").append(element("span", "Also linked on the listing"));
        const names = { trip_advisor: "Tripadvisor", tripcom: "Trip.com", bookingcom: "Booking.com" };
        for (const [provider, url] of providers) sourceLink(names[provider] || provider, url);
    }
    byId("refresh").onclick = () => startReport(record.id, hotel.name);
    showView("dashboard");
}

categorySelect.onchange = () => showCategory(categorySelect.value);
byId("previous").onclick = () => { excerptPage--; showExcerpts(); };
byId("next-page").onclick = () => { excerptPage++; showExcerpts(); };
window.addEventListener("hashchange", navigate);
navigate();
