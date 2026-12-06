# M-a rănit

Folosește formularul când un articol de pe IZZ.ro te-a rănit sau a rănit pe altcineva: o eroare de fapt care ți-a făcut rău, date personale publicate, o victimă care poate fi recunoscută, un risc fizic. Criteriul complet e pe pagina [Corecții publice](/legal/corrections/). Dacă e doar o greșeală de fapt fără vătămare, folosește „Raportează o eroare” din subsolul site-ului.

**Dacă ești în pericol acum, sună la 112.** Formularul nu e un serviciu de urgență și nu e citit în timp real.

## Ce se întâmplă cu sesizarea

- O citește un om. Sesizarea **nu retrage nimic și nu publică nimic automat**; ea declanșează examinarea descrisă în [Corecții publice](/legal/corrections/).
- Dacă vătămarea se confirmă, articolul se retrage. Retragerea durează de regulă 25-39 de minute de la decizie, nu de la sesizare.
- Nu promitem un răspuns personal. Dacă lași un contact, îl folosim doar pentru această sesizare.

## Ce păstrăm

Păstrăm adresa paginii, textul tău și contactul (dacă îl scrii), **90 de zile**, apoi se șterg singure. Noi nu păstrăm adresa ta IP în baza de sesizări; ea ajunge la Cloudflare Turnstile pentru verificarea anti-roboți (pe lângă procesarea tehnică a conexiunii de către Cloudflare). Nu scrie mai multe date personale decât e nevoie; poți cere ștergerea mai devreme la **contact@izz.ro**. Vezi și [Confidențialitate](/legal/privacy/).

<form id="ranit-form" class="ranit-form" action="/ranit/trimite" method="post" novalidate>
  <p><label for="ranit-url">Adresa paginii de pe izz.ro</label>
  <span id="ranit-url-hint" class="ranit-hint">Copiază adresa exactă, începând cu https://izz.ro/</span>
  <input id="ranit-url" name="url" type="url" required maxlength="300" placeholder="https://izz.ro/..." aria-describedby="ranit-url-hint" autocorrect="off" autocapitalize="none" spellcheck="false"></p>
  <p><label for="ranit-ce">Ce s-a întâmplat și ce fel de vătămare a produs</label>
  <span id="ranit-ce-hint" class="ranit-hint">Între 10 și 2000 de caractere.</span>
  <textarea id="ranit-ce" name="ce" required minlength="10" maxlength="2000" rows="7" aria-describedby="ranit-ce-hint"></textarea></p>
  <p><label for="ranit-contact">Contact, dacă vrei un răspuns (opțional)</label>
  <input id="ranit-contact" name="contact" type="text" maxlength="200"></p>
  <div class="cf-turnstile" data-sitekey="0x4AAAAAAGh1idBCd_Kb26bN" data-language="ro" data-action="ranit"></div>
  <p><button type="submit">Trimite sesizarea</button></p>
  <p id="ranit-stare" role="status" aria-live="polite"></p>
</form>

<p id="ranit-fara-js" class="ranit-hint">Dacă formularul nu se încarcă sau ai JavaScript oprit, scrie direct la <strong>contact@izz.ro</strong>.</p>
<noscript><p class="ranit-eroare">Verificarea anti-roboți necesită JavaScript. Fără JavaScript, trimite sesizarea prin e-mail la <strong>contact@izz.ro</strong>.</p></noscript>
