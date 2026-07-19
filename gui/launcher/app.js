let selectedTool = "audio-fixer";
let selectedProject = "";

document.querySelectorAll(".card").forEach(card => {
  card.addEventListener("click", () => {
    document.querySelectorAll(".card").forEach(c => c.classList.remove("selected"));
    card.classList.add("selected");
    selectedTool = card.dataset.tool;
    updateLaunchButton();
  });
});

const projectSelect = document.getElementById("project-select");
projectSelect.addEventListener("change", () => {
  selectedProject = projectSelect.value;
  updateLaunchButton();
});

function updateLaunchButton() {
  document.getElementById("launch-btn").disabled = !(selectedTool && selectedProject);
}

async function loadProjects(retries = 3) {
  for (let i = 0; i < retries; i++) {
    try {
      const res = await fetch("/api/projects");
      if (!res.ok) throw new Error("Server error: " + res.status);
      const projects = await res.json();
      projectSelect.innerHTML = '<option value="" disabled selected>Select a project...</option>';
      if (projects.length === 0) {
        projectSelect.innerHTML = '<option value="" disabled>No projects with audio found</option>';
        return;
      }
      projects.forEach(p => {
        const opt = document.createElement("option");
        opt.value = p;
        opt.textContent = p;
        projectSelect.appendChild(opt);
      });
      return;
    } catch (err) {
      if (i < retries - 1) {
        await new Promise(r => setTimeout(r, 1000));
      } else {
        projectSelect.innerHTML = '<option value="" disabled>Failed: ' + err.message + '</option>';
      }
    }
  }
}

loadProjects();

document.getElementById("launch-btn").addEventListener("click", () => {
  if (!selectedTool || !selectedProject) return;
  window.location.href = "/tools/" + selectedTool + "/?project=" + encodeURIComponent(selectedProject);
});
