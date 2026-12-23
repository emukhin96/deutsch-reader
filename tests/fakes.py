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
