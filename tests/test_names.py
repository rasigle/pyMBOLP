from mbolp.actions.names import exact_name, unique_name, unique_v5_name, v5_name


class TestV5Name:
    def test_replaces_dots_with_underscores(self) -> None:
        assert v5_name("MB_GluingStatements.GlueOn") == "MB_GluingStatements_GlueOn"

    def test_replaces_spaces_and_odd_characters(self) -> None:
        assert v5_name("Glue On / Off") == "Glue_On_Off"

    def test_prefixes_numeric_proc(self) -> None:
        assert v5_name("212", fallback="T") == "T_212"

    def test_empty_falls_back(self) -> None:
        assert v5_name("   ", fallback="Item") == "Item"


class TestExactName:
    def test_keeps_hash_and_dots(self) -> None:
        assert (
            exact_name("MB_StudWelding_Weld.MB_StudWeldingUT#WeldLIN")
            == "MB_StudWelding_Weld.MB_StudWeldingUT#WeldLIN"
        )

    def test_empty_falls_back(self) -> None:
        assert exact_name("   ", fallback="Action") == "Action"


class TestUniqueName:
    def test_keeps_hash_and_suffixes_on_collision(self) -> None:
        used: set[str] = set()
        first = unique_name(
            ["MB_StudWeldingUT#WeldLIN"],
            used,
            fallback="MB_StudWeldingUT#WeldLIN",
        )
        second = unique_name(
            ["MB_StudWeldingUT#WeldLIN"],
            used,
            fallback="MB_StudWeldingUT#WeldLIN",
        )
        assert first == "MB_StudWeldingUT#WeldLIN"
        assert second == "MB_StudWeldingUT#WeldLIN_2"


class TestUniqueV5Name:
    def test_uses_first_unused_candidate(self) -> None:
        used: set[str] = set()
        first = unique_v5_name(["GlueOn", "GlueOff"], used, fallback="OP")
        second = unique_v5_name(["GlueOn", "GlueOff"], used, fallback="OP")
        assert first == "GlueOn"
        assert second == "GlueOff"

    def test_suffixes_when_all_candidates_are_used(self) -> None:
        used = {"GlueOn", "OP"}
        name = unique_v5_name(["GlueOn"], used, fallback="OP")
        assert name == "OP_2"
        assert name in used

    def test_skips_blank_candidates(self) -> None:
        used: set[str] = set()
        assert unique_v5_name(["", None, "Init"], used, fallback="OP") == "Init"
