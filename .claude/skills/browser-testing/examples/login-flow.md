# Example: REIS KYC Login Flow

## Steps

```
1. browser_navigate → http://localhost:8081/
   → Redirects to /public/login?returnUrl=%2F

2. browser_snapshot
   → Look for:
     - textbox "Nom d'utilisateur" [ref=e12]
     - textbox "Mot de passe" [ref=e15]
     - button "Se connecter" [ref=e19]

3. browser_fill_form
   → fields:
     - { name: "Username", type: "textbox", ref: "e12", value: "admin" }
     - { name: "Password", type: "textbox", ref: "e15", value: "<password>" }

4. browser_click → ref for "Se connecter" button

5. browser_snapshot
   → Verify: page URL changed to /users/edit/self
   → Verify: menu sections visible (Flux de travail, Services client, etc.)
   → Check for error banner: "Une erreur est survenue."
```

## Expected Result

- Page title: "Reis KYC"
- Dashboard with full menu sidebar
- Footer shows: "Vneuron © Reis™ RCS 5.2.2"
