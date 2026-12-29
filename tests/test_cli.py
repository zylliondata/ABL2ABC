import json
from pathlib import Path

from click.testing import CliRunner

from amt2abc.cli import main


def test_version():
    runner = CliRunner()
    result = runner.invoke(main, ["--version"])
    assert result.exit_code == 0
    assert "amt2abc" in result.output


def test_list():
    runner = CliRunner()
    result = runner.invoke(main, ["list"])
    assert result.exit_code == 0
    assert "AMT2ABC" in result.output
    assert "AMTs:" in result.output


def test_info_existing():
    runner = CliRunner()
    result = runner.invoke(main, ["info", "AMT_DC_THERMO_002"])
    assert result.exit_code == 0
    assert "AMT_DC_THERMO_002" in result.output
    assert "Triplets" in result.output


def test_info_json():
    runner = CliRunner()
    result = runner.invoke(
        main, ["info", "AMT_DC_THERMO_002", "--format", "json"]
    )
    assert result.exit_code == 0
    assert '"id": "AMT_DC_THERMO_002"' in result.output


def test_info_missing():
    runner = CliRunner()
    result = runner.invoke(main, ["info", "DOES_NOT_EXIST"])
    assert result.exit_code != 0
    assert "not found" in result.output


def test_graph_path():
    runner = CliRunner()
    result = runner.invoke(main, ["graph", "mold_temperature", "porosity_rate"])
    assert result.exit_code == 0
    assert "Path:" in result.output


def test_graph_no_path():
    runner = CliRunner()
    result = runner.invoke(main, ["graph", "xyz_unknown", "porosity_rate"])
    assert result.exit_code == 0
    assert "No path" in result.output


def test_compile():
    runner = CliRunner()
    result = runner.invoke(main, ["compile", "reduce porosity"])
    assert result.exit_code == 0
    assert "Goal:" in result.output
    assert "Matched AMTs" in result.output


def test_build():
    runner = CliRunner()
    result = runner.invoke(main, ["build"])
    assert result.exit_code == 0
    assert "AMTs:" in result.output
    assert "Status: OK" in result.output


def test_build_export(tmp_path):
    out = tmp_path / "graph.json"
    runner = CliRunner()
    result = runner.invoke(main, ["build", "--export", str(out)])
    assert result.exit_code == 0
    assert out.exists()


def test_goal_parse():
    runner = CliRunner()
    result = runner.invoke(main, ["goal", "reduce porosity rate"])
    assert result.exit_code == 0
    assert "Target variable: porosity" in result.output
    assert "Desired direction: decrease" in result.output


def test_abl_inspect():
    runner = CliRunner()
    result = runner.invoke(
        main, ["abl", "data/abl/reduce-porosity-loop.yaml"]
    )
    assert result.exit_code == 0
    assert "ABL: ABL_DC_POROSITY_REDUCTION" in result.output
    assert "Steps: 4" in result.output


def test_abl_json():
    runner = CliRunner()
    result = runner.invoke(
        main,
        ["abl", "data/abl/reduce-porosity-loop.yaml", "--format", "json"],
    )
    assert result.exit_code == 0
    assert '"id": "ABL_DC_POROSITY_REDUCTION"' in result.output


def test_abl_missing_file():
    runner = CliRunner()
    result = runner.invoke(main, ["abl", "data/abl/nope.yaml"])
    assert result.exit_code != 0
    assert "Cannot read" in result.output


def test_compile_from_abl():
    runner = CliRunner()
    result = runner.invoke(
        main, ["compile", "--abl", "data/abl/reduce-porosity-loop.yaml"]
    )
    assert result.exit_code == 0
    assert "Recommended ABCs: 3" in result.output


def test_compile_requires_input():
    runner = CliRunner()
    result = runner.invoke(main, ["compile"])
    assert result.exit_code != 0
    assert "Provide GOAL text or --abl" in result.output


def test_validate_bundled_abl():
    runner = CliRunner()
    result = runner.invoke(
        main, ["validate", "data/abl/reduce-porosity-loop.yaml"]
    )
    assert result.exit_code == 0
    assert "Status: OK" in result.output
    assert "Errors: 0" in result.output


def test_validate_json():
    runner = CliRunner()
    result = runner.invoke(
        main,
        [
            "validate",
            "data/abl/reduce-porosity-loop.yaml",
            "--format",
            "json",
        ],
    )
    assert result.exit_code == 0
    assert '"valid": true' in result.output


def test_validate_invalid_abl(tmp_path):
    path = tmp_path / "invalid.yaml"
    path.write_text(
        "id: ABL_BAD\nname: Bad\n"
        "goal:\n  text: reduce porosity\n",
        encoding="utf-8",
    )
    runner = CliRunner()
    result = runner.invoke(main, ["validate", str(path)])
    assert result.exit_code == 1
    assert "Status: INVALID" in result.output
    assert "ABL_GOAL_MISSING_TARGET" in result.output
    assert "ABL_NO_STEPS" in result.output


def test_validate_missing_file():
    runner = CliRunner()
    result = runner.invoke(main, ["validate", "data/abl/nope.yaml"])
    assert result.exit_code != 0
    assert "Cannot read" in result.output


def test_compile_abl_reports_validation():
    runner = CliRunner()
    result = runner.invoke(
        main, ["compile", "--abl", "data/abl/reduce-porosity-loop.yaml"]
    )
    assert result.exit_code == 0
    assert "validation: OK" in result.output


def test_validate_requires_input():
    runner = CliRunner()
    result = runner.invoke(main, ["validate"])
    assert result.exit_code != 0
    assert "Provide PATH(s)" in result.output


def test_validate_all_bundled():
    runner = CliRunner()
    result = runner.invoke(main, ["validate", "--all"])
    assert result.exit_code == 0
    assert "ABL: ABL_DC_POROSITY_REDUCTION" in result.output
    assert "Summary: 1/1 ABL(s) valid" in result.output


def test_validate_all_json():
    runner = CliRunner()
    result = runner.invoke(main, ["validate", "--all", "--format", "json"])
    assert result.exit_code == 0
    payload = json.loads(result.output)
    assert payload["total"] == 1
    assert payload["valid"] == 1
    assert payload["invalid"] == 0
    first = payload["results"][0]
    assert first["abl_id"] == "ABL_DC_POROSITY_REDUCTION"
    assert first["path"].endswith("reduce-porosity-loop.yaml")


def test_validate_directory_reports_summary(tmp_path):
    good = Path("data/abl/reduce-porosity-loop.yaml").read_text(
        encoding="utf-8"
    )
    bad = Path("tests/fixtures/abl/invalid-loop.yaml").read_text(
        encoding="utf-8"
    )
    (tmp_path / "good-loop.yaml").write_text(good, encoding="utf-8")
    (tmp_path / "bad-loop.yaml").write_text(bad, encoding="utf-8")
    runner = CliRunner()
    result = runner.invoke(main, ["validate", str(tmp_path)])
    assert result.exit_code == 1
    assert "ABL: ABL_DC_POROSITY_REDUCTION" in result.output
    assert "ABL: ABL_QC_INVALID" in result.output
    assert "ABL_NO_STEPS" in result.output
    assert "Summary: 1/2 ABL(s) valid" in result.output


def test_validate_directory_json_marks_invalid(tmp_path):
    bad = Path("tests/fixtures/abl/invalid-loop.yaml").read_text(
        encoding="utf-8"
    )
    (tmp_path / "bad-loop.yaml").write_text(bad, encoding="utf-8")
    runner = CliRunner()
    result = runner.invoke(
        main, ["validate", str(tmp_path), "--format", "json"]
    )
    assert result.exit_code == 1
    payload = json.loads(result.output)
    assert payload["total"] == 1
    assert payload["valid"] == 0
    assert payload["invalid"] == 1
    assert payload["errors"] >= 1
    assert payload["results"][0]["valid"] is False


def test_validate_directory_parse_error(tmp_path):
    (tmp_path / "broken.yaml").write_text(
        "id: [unclosed", encoding="utf-8"
    )
    runner = CliRunner()
    result = runner.invoke(main, ["validate", str(tmp_path)])
    assert result.exit_code == 1
    assert "ABL_PARSE_ERROR" in result.output
    assert "Summary: 0/1 ABL(s) valid" in result.output


def test_validate_multiple_files(tmp_path):
    good = Path("data/abl/reduce-porosity-loop.yaml").read_text(
        encoding="utf-8"
    )
    first = tmp_path / "first.yaml"
    second = tmp_path / "second.yml"
    first.write_text(good, encoding="utf-8")
    second.write_text(good.replace("ABL_DC_POROSITY_REDUCTION", "ABL_COPY"),
                      encoding="utf-8")
    runner = CliRunner()
    result = runner.invoke(main, ["validate", str(first), str(second)])
    assert result.exit_code == 0
    assert "Summary: 2/2 ABL(s) valid" in result.output
    assert "ABL_COPY" in result.output
