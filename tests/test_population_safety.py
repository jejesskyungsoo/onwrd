import pytest

from scripts.run_population import write_report


def test_population_report_is_restricted_to_local_json(tmp_path):
    report_dir = tmp_path / "data-population"
    report_dir.mkdir()
    workbook = tmp_path / "source.xlsx"
    for destination in (workbook, report_dir / "source.xlsx", tmp_path / "report.json"):
        with pytest.raises(ValueError):
            write_report(report_dir, destination, {"status": "checked"})
        assert not destination.exists()

    checked = write_report(report_dir, report_dir / "statistics.json", {"status": "checked"})
    assert checked.is_file()
