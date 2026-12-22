from app.services.chatbot.text_utils import chunk_tags, normalize_db_name, normalize_name, space_glued, split_chunks


def test_normalize_name_strips_parens_and_export_name():
    assert normalize_name("중외5%포도당생리식염액(수출명:5%DextroseinnormalsalineInj.)") == "중외5%포도당생리식염액"
    assert normalize_name("파리나졸정10mg(라베프라졸나트륨)") == "파리나졸정10mg"
    assert normalize_name(" 동구 에페리손정 ") == "동구에페리손정"


def test_normalize_name_handles_nested_parens():
    assert normalize_name("클라멘틴정(아목시실린:클라불란산칼륨(7:1))") == "클라멘틴정"


def test_split_chunks_respects_max_len_and_keeps_numbers():
    text = "1) 이 약은 1회 1정, 1일 3회 복용한다. " * 400  # 약 1만 자
    chunks = split_chunks(text)
    assert all(len(c) <= 500 for c in chunks)
    assert "".join(chunks).count("1회 1정") == 400


def test_split_chunks_breaks_on_numbered_items():
    chunks = split_chunks("1) 첫 항목이다.\n2) 둘째 항목이다.", max_len=10)
    assert chunks[0].startswith("1)") and chunks[1].startswith("2)")


def test_split_chunks_force_splits_long_sentence():
    chunks = split_chunks("가나다 " * 300, max_len=100)
    assert all(len(c) <= 100 for c in chunks) and len(chunks) > 1


def test_split_chunks_empty():
    assert split_chunks("") == []


def test_space_glued_only_adds_space():
    text = "저혈압이 나타날 수 있다.드물게 실신이 있다."
    assert space_glued(text) == "저혈압이 나타날 수 있다. 드물게 실신이 있다."
    assert space_glued("복용하지 마십시오.2) 의사와 상의하십시오.") == "복용하지 마십시오. 2) 의사와 상의하십시오."
    assert split_chunks(text) == [text]  # 근거를 묶는 경계는 그대로 둔다


def test_space_glued_keeps_decimals_and_item_letters():
    for text in ("발현율은 0.05%(2/4,033명)이다.", "가.나.다.라 항을 참고한다.", "(이 약은 처방에 따른다.)"):
        assert space_glued(text) == text


def test_chunk_tags():
    assert set(chunk_tags("졸음을 유발할 수 있으므로 자동차 운전 등 위험한 기계조작을 하지 않도록")) >= {
        "drowsy",
        "driving",
    }
    assert "alcohol" in chunk_tags("음주는 피한다")
    assert "food" in chunk_tags("자몽주스와 함께 복용 시 혈중농도가 증가")
    assert "missed" in chunk_tags("복용을 잊은 경우 생각난 즉시 복용한다")
    assert chunk_tags("") == []


def test_dizzy_tag_matches_both_spellings():
    for text in ("어지러움이 나타날 수 있다", "드물게 어지럼, 두통", "어지럼증이 보고되었다"):
        assert "dizzy" in chunk_tags(text)


def test_drowsy_tag_ignores_ingredient_names_and_sedative_drugs():
    for text in (
        "다른 티아졸리딘디온계 약물과 병용 투여할 때",
        "리네졸리드 또는 정맥주사용 메틸렌블루",
        "다른 감기약, 해열진통제, 진정제를 복용하지 말 것",
        "경련이 있을 경우에는 디아제팜으로 진정시킨다",
    ):
        assert "drowsy" not in chunk_tags(text)


def test_drowsy_tag_keeps_symptoms():
    for text in (
        "졸리거나 나른할 수 있다",
        "졸린 증상",
        "과도한 졸림",
        "중추신경계: 진정, 두통",
        "진정작용이 나타날 수 있다",
        "깊은 진정, 호흡억제",
        "진정제와 함께 복용하면 졸음이 심해질 수 있다",
    ):
        assert "drowsy" in chunk_tags(text)


def test_alcohol_tag_ignores_surgery_and_technique_words():
    assert "alcohol" not in chunk_tags("수술 전후 및 기술적 시술 시 주의한다")
    assert "alcohol" in chunk_tags("술을 마시면 졸음이 심해진다")


def test_food_tag_accepts_juice_spelling_variant():
    assert "food" in chunk_tags("오렌지쥬스와 병용시")


def test_alcohol_tag_ignores_procedure_suffix_and_lips():
    assert "alcohol" not in chunk_tags("위 절제술 후 환자 및 관상동맥 우회술")
    assert "alcohol" not in chunk_tags("입술이 붓는 경우")
    assert "alcohol" in chunk_tags("알코올과 함께 복용 시")
    assert "alcohol" in chunk_tags("술, 담배를 피한다")


def test_alcohol_tag_ignores_sulfa_and_sulfonate():
    assert "alcohol" not in chunk_tags("술파메톡사졸 및 술폰산염 계면활성제")


def test_normalize_db_name_matches_team_loader():
    # scripts/load_e_yak.py normalize_name과 같은 규칙: NFKC, 공백 제거, 소문자 (괄호는 남김)
    assert normalize_db_name(" 타이레놀정 500밀리그람(아세트아미노펜) ") == "타이레놀정500밀리그람(아세트아미노펜)"
    assert normalize_db_name("ＡＢＣ정") == "abc정"


def test_alcohol_tag_ignores_injection_words():
    # '정맥주사'의 '맥주', '국소주사'의 '소주'는 술이 아니다
    assert "alcohol" not in chunk_tags("정맥주사로 투여한다. 정맥주입 후 관찰한다.")
    assert "alcohol" not in chunk_tags("국소주사 부위에 통증이 나타날 수 있다.")
    assert "alcohol" in chunk_tags("맥주나 소주 등 술과 함께 복용하지 않는다.")


def test_josa_follows_final_consonant():
    from app.services.chatbot.text_utils import josa

    assert josa("'스틸녹스'", "과", "와") == "와"
    assert josa("'타이레놀'", "과", "와") == "과"
    assert josa("'게보린'", "을", "를") == "을"
    assert josa("'코푸정', '스틸녹스'", "을", "를") == "를"
    assert josa("'Tylenol'", "과", "와") == "과(와)"  # 끝 글자가 한글이 아니면 둘 다
