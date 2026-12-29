const box = document.getElementById("complaint");
if (box) {
  const count = document.getElementById("count");
  const update = () => (count.textContent = `${box.value.length}/1000`);
  box.addEventListener("input", update);
  update();
}
