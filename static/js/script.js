
// Get search elements
const searchInput = document.getElementById("skillSearch");
const searchButton = document.getElementById("searchBtn");
const skillCards = document.querySelectorAll(".skill-card");
const noResults = document.getElementById("noResults");

// Search function
function searchSkills() {

    const searchText = searchInput.value.toLowerCase().trim();

    let visibleCount = 0;

    skillCards.forEach(function(card) {

        const skillName = card.textContent.toLowerCase();

        if (skillName.includes(searchText)) {
            card.style.display = "block";
            visibleCount++;
        } else {
            card.style.display = "none";
        }

    });

    // Show message if no skills match
    noResults.hidden = visibleCount !== 0;
}

// Search button click
searchButton.addEventListener("click", searchSkills);

// Search while typing
searchInput.addEventListener("input", searchSkills);
