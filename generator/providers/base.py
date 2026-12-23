"""Interfata comuna pentru furnizorii AI. process.py nu stie ce provider e dedesubt."""


class Provider:
    name = "base"

    # Contoare pentru detectarea unei caderi AI SISTEMICE (model retras, cheie/quota
    # moarta). process.py inghite erorile per-apel intentionat (regula 'No mangled
    # output': un articol care nu se poate procesa se amana, nu se publica brut), asa
    # ca fara aceste contoare o cadere TOTALA e indistinctibila de "n-a fost nimic nou".
    # run() le citeste ca sa semnaleze zgomotos si sa iasa non-zero (CI rosu, deploy sarit).
    calls = 0
    failures = 0
    last_error = None

    def available(self) -> bool:
        """True daca providerul are cheia/SDK-ul necesar si poate fi apelat."""
        raise NotImplementedError

    def complete(self, system: str, user: str) -> str:
        """Wrapper instrumentat: numara apelurile + esecurile totale, apoi deleaga la
        `_complete` al providerului concret. Nu inghite exceptia (o re-arunca, ca
        process.py sa amane articolul ca inainte) -- doar o CONTABILIZEAZA.
        Din Felia 5: fiecare apel lasa si o linie in jurnalul AI
        (`generator/jurnal_ai.py`), fara sa poata rupe apelul."""
        import time

        self.calls += 1
        t0 = time.perf_counter()
        try:
            rezultat = self._complete(system, user)
        except Exception as exc:
            self.failures += 1
            self.last_error = f"{type(exc).__name__}: {exc}"
            self._jurnal(False, self.last_error, t0)
            raise
        self._jurnal(True, None, t0)
        return rezultat

    def _jurnal(self, ok: bool, error, t0) -> None:
        try:
            import time

            from generator.jurnal_ai import jurnalizeaza

            jurnalizeaza(
                provider=getattr(self, "name", "base"),
                model=getattr(self, "model", None) or getattr(self.__class__, "MODEL", None),
                ok=ok,
                error=error,
                duration_ms=int((time.perf_counter() - t0) * 1000),
                calls=self.calls,
                failures=self.failures,
            )
        except Exception:
            pass

    def numar_provideri(self) -> int:
        """Cate COTE distincte stau in spatele acestui obiect. Unu, pentru un provider singur.

        DE CE EXISTA: bugetul de apeluri al pipeline-ului (`MAX_AI_CALLS_PER_RUN`) era o cifra
        globala, deci adaugarea unui al doilea provider gratuit nu adauga capacitate — doar
        rezilienta. Fiecare provider are propria cota free (Gemini RPD/TPM, Cerebras 1M
        tokeni/zi, Groq rate-limit — `ai_gateway/registry.yaml`), deci bugetul real al unei
        rulari e suma lor. Vezi `main.buget_apeluri_ai`.
        """
        return 1

    def _complete(self, system: str, user: str) -> str:
        """Implementarea reala a providerului. Returneaza textul raspunsului (de obicei JSON)."""
        raise NotImplementedError
