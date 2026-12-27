// The two icons, drawn as small SVG pictures. "currentColor" makes them follow the CSS colour.
const EYE_ICON = '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M1 12s4-7 11-7 11 7 11 7-4 7-11 7S1 12 1 12z"/><circle cx="12" cy="12" r="3"/></svg>';
const EYE_OFF_ICON = '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M1 12s4-7 11-7 11 7 11 7-4 7-11 7S1 12 1 12z"/><circle cx="12" cy="12" r="3"/><line x1="3" y1="3" x2="21" y2="21"/></svg>';
// The second icon is the same eye with a diagonal line through it.

document.querySelectorAll('input[type="password"]').forEach(function (input) {
    // Finds EVERY password box on the page and runs the code below once for each one.
    // So sign up, sign in, change password and reset password all get it, with no change to those templates.

    const wrapper = document.createElement("div");
    wrapper.className = "password-field";
    input.parentNode.insertBefore(wrapper, input);
    wrapper.appendChild(input);
    // Puts the password box inside a new <div>, so the button can sit on top of the box's right side.

    const button = document.createElement("button");
    button.type = "button";
    // type="button" is important: without it, clicking the eye would SUBMIT the form.
    button.className = "password-toggle";
    button.setAttribute("aria-label", "Show password");
    // aria-label = what screen readers say for blind users, since the button only has an icon.
    button.setAttribute("aria-pressed", "false");
    button.innerHTML = EYE_ICON;
    wrapper.appendChild(button);

    button.addEventListener("click", function () {
        // Runs every time this eye is clicked.
        const isHidden = input.type === "password";
        input.type = isHidden ? "text" : "password";
        // Hidden: show it as normal text. Showing: hide it again.
        button.innerHTML = isHidden ? EYE_OFF_ICON : EYE_ICON;
        button.setAttribute("aria-label", isHidden ? "Hide password" : "Show password");
        button.setAttribute("aria-pressed", String(isHidden));
        input.focus();
        // Puts the cursor back in the box, so the person can keep typing.
    });
});