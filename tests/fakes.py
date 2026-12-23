from reader.language import Analysis, Meaning


class FakeEngine:
    """Подставное сопоставление: пары и оценки задаёт тест."""

    def __init__(self, beads=None, scores=None, error=None):
        self._beads, self._scores, self.error = beads, scores, error

    def beads(self, de, ru):
        if self.error:
            raise self.error
        if self._beads is not None:
            return self._beads
        return [([i], [i] if i < len(ru) else []) for i in range(len(de))]

    def similarities(self, pairs):
        return self._scores or [0.9] * len(pairs)


class FakeModel:
    """Подставная языковая модель. error задаёт сбой, asked хранит запросы."""

    def __init__(self, error=None):
        self.error, self.asked, self.before_answer = error, [], lambda: None

    def translate(self, text, context):
        self.asked.append((text, context))
        self.before_answer()
        if self.error:
            raise self.error
        return Meaning("der Traum", "сон", "мечта", "die Träume")

    def analyse(self, context):
        self.asked.append(("разбор", context))
        self.before_answer()
        if self.error:
            raise self.error
        return Analysis("Это было никакой сон.", [{"de": "kein Traum sein", "meaning": "быть явью", "literal": "никаким сном быть"}],
                        "Глагол стоит на втором месте.", "Переводчик передал фразу точно.")
