"""Safe experiment-control failures; never carry source or provider bodies."""


class ExperimentInputError(Exception):
    def __init__(self, category: str, safe_message: str):
        self.category, self.safe_message = category, safe_message
        super().__init__(safe_message)
