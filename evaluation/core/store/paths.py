"""Where things live. Root = env EVALHUB_HOME, else the evaluation/ folder."""
import os
from pathlib import Path

ENV_HOME = "EVALHUB_HOME"
DEFAULT_EXPERIMENT = "e0"


def default_home():
    env = os.environ.get(ENV_HOME)
    if env:
        return Path(env)
    return Path(__file__).resolve().parents[2]


class Paths:
    """Path builder for one evaluation root (data/ and private/ live inside)."""

    def __init__(self, home=None, experiment=DEFAULT_EXPERIMENT):
        self.home = Path(home) if home is not None else default_home()
        self.experiment = experiment

    # roots
    @property
    def data(self):
        return self.home / "data"

    @property
    def private(self):
        return self.home / "private"

    # private/ files
    @property
    def config(self):
        return self.private / "config.json"

    @property
    def models(self):
        return self.private / "models.jsonl"

    @property
    def prompts(self):
        return self.private / "prompts.jsonl"

    @property
    def passages(self):
        return self.private / "passages.jsonl"

    @property
    def model_checks(self):
        """Runs of the model availability check (private; never exported)."""
        return self.private / "model_checks.jsonl"

    @property
    def texts_dir(self):
        return self.private / "texts"

    def text_dir(self, text_uid):
        return self.texts_dir / text_uid

    def text_file(self, text_uid):
        return self.text_dir(text_uid) / "text.jsonl"

    def alignments_file(self, text_uid):
        """Manual sentence matching of one text (all its versions)."""
        return self.text_dir(text_uid) / "alignments.jsonl"

    def version_dir(self, text_uid, version):
        return self.text_dir(text_uid) / ("v%d" % version)

    @property
    def experiment_dir(self):
        return self.private / "experiments" / self.experiment

    @property
    def experiment_file(self):
        return self.experiment_dir / "experiment.jsonl"

    @property
    def tests_file(self):
        return self.experiment_dir / "tests.jsonl"

    def test_dir(self, test_uid):
        return self.experiment_dir / "tests" / test_uid

    def requests_file(self, test_uid):
        return self.test_dir(test_uid) / "requests.jsonl"

    def marks_file(self, test_uid):
        return self.test_dir(test_uid) / "marks.jsonl"

    def grades_file(self, test_uid):
        return self.test_dir(test_uid) / "grades.jsonl"

    def pairs_file(self, test_uid):
        return self.test_dir(test_uid) / "pairs.jsonl"

    @property
    def journal(self):
        return self.experiment_dir / "journal.jsonl"

    @property
    def state_dir(self):
        return self.private / "state"

    @property
    def queue(self):
        return self.state_dir / "queue.jsonl"

    @property
    def lock(self):
        return self.state_dir / "lock.json"
