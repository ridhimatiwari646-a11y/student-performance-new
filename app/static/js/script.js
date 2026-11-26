// Any form with a data-confirm attribute asks before submitting.
// (Handled here instead of inline onsubmit="..." so the page can use a
// strict Content-Security-Policy.)
document.addEventListener("submit", function (event) {
    var message = event.target.getAttribute("data-confirm");
    if (message && !window.confirm(message)) {
        event.preventDefault();
    }
});
