from app.auth import hash_password, verify_password


def test_hash_password_can_be_verified():
    password = "senha-de-teste"
    password_hash = hash_password(password)

    assert password_hash != password
    assert verify_password(password, password_hash)


def test_hash_password_rejects_a_different_password():
    password_hash = hash_password("senha-original")

    assert not verify_password("senha-incorreta", password_hash)
