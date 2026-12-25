// Sondage de renouvellement : seuls les modules du departement choisi sont proposes. Sans ce script,
// tous restent listes par departement et le formulaire s'envoie pareil.
// Les groupes sont retires de la page puis remis : un iPhone affiche les options cachees en CSS.
(() => {
    const form = document.querySelector('.his-acad-renewal');
    const faculty = form?.querySelector('#faculty_id');
    const block = form?.querySelector('.his-acad-modules');
    if (!faculty || !block) {
        return;
    }
    const emptied = block.querySelector('.his-acad-modules-emptied');
    const lists = [...block.querySelectorAll('select[name^="module_"]')].map((select) => ({
        select,
        groups: [...select.querySelectorAll('optgroup')],
    }));

    const clearDetails = (select) => {
        const wish = select.closest('.his-acad-wish');
        wish.querySelectorAll('input:checked').forEach((input) => (input.checked = false));
        wish.querySelectorAll('select').forEach((other) => (other.value = ''));
    };

    // changed : l'enseignant vient de changer de departement. Sinon (ouverture, retour arriere, erreur),
    // un module deja choisi reste, quel que soit son departement.
    const filter = (changed) => {
        let lost = false;
        for (const { select, groups } of lists) {
            const chosen = select.value;
            const own = groups.filter((group) => group.dataset.faculty === faculty.value);
            const keeps = (group) => !changed && chosen && group.querySelector(`option[value="${chosen}"]`);
            // Un departement sans module les propose tous : sinon ses enseignants ne pourraient pas repondre.
            const shown = own.length ? groups.filter((group) => own.includes(group) || keeps(group)) : groups;
            select.replaceChildren(select.options[0], ...shown);
            select.value = chosen;
            if (select.selectedIndex < 0) {
                clearDetails(select);
                lost = true;
            }
            if (chosen && select.value) {
                select.closest('details')?.setAttribute('open', 'open');
            }
        }
        block.hidden = !faculty.value;
        if (changed) {
            emptied.hidden = !lost;
        }
    };

    faculty.addEventListener('change', () => filter(true));
    // Le navigateur peut remettre le departement apres un retour arriere, une fois ce script passe.
    window.addEventListener('pageshow', () => filter(false));
    filter(false);
})();
