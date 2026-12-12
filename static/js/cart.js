// Cart page: hide the mobile checkout bar while the summary's own checkout button is on screen.
(function () {
  var bar = document.getElementById("cart-sticky");
  var cta = document.getElementById("checkout-cta");
  if (!bar || !cta || !("IntersectionObserver" in window)) return;
  new IntersectionObserver(function (entries) {
    bar.classList.toggle("away", entries[0].isIntersecting);
  }).observe(cta);
})();
