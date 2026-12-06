from .conftest import TEST_PASSWORD
from .test_onwrd import R, access, action, create, edit, master, ok, order


def upload(client, resource, row, content=b"%PDF-1.4\n%%EOF", filename="uji.pdf"):
    return client.post(f"/api/supporting-files/{resource}/{row['id']}", params={"version": row["version"]},
                       files={"file": (filename, content, "application/pdf")})


def test_customer_addresses_and_private_legal_versions(client):
    refs = master(client)
    customer_id = refs[2]
    other = create(client, "customers", name="Perusahaan uji lain")
    site = create(client, "customer_sites", customer_id=customer_id, name="Kantor Semarang", kind="kantor pusat")
    factory = create(client, "customer_sites", customer_id=customer_id, name="Pabrik", kind="pabrik")
    assert order(client, refs, site_id=factory["id"])["site_id"] == factory["id"]
    rows = ok(client.get(R + "customer_sites", params={"f_customer_id": customer_id}))["items"]
    assert {row["id"] for row in rows} == {site["id"], factory["id"]}

    legal = "customer_legal_documents"
    access(client, "bd")
    item = create(client, legal, customer_id=customer_id, kind="NIB", title="Legalitas uji")
    other_item = create(client, legal, customer_id=other["id"], kind="NPWP", title="Legalitas lain")
    assert client.patch(R + f"{legal}/{item['id']}", json={
        "version": item["version"], "status": "terverifikasi",
    }).status_code == 422
    assert upload(client, legal, item, content=b"invalid").status_code == 422
    initial_file = ok(upload(client, legal, item), 201)
    assert upload(client, legal, item).status_code == 409
    verified = edit(client, legal, dict(item, version=initial_file["version"]), status="terverifikasi")
    ok(upload(client, legal, verified, filename="versi-2.pdf"), 201)
    path = f"/api/supporting-files/{legal}/{item['id']}"
    download = path + f"/{initial_file['id']}/download"
    assert [row["revision"] for row in ok(client.get(path))] == [2, 1]
    assert ok(client.get(R + f"{legal}/{item['id']}"))["item"]["status"] == "belum_diverifikasi"
    response = client.get(download)
    assert response.content == b"%PDF-1.4\n%%EOF"
    assert response.headers["cache-control"] == "no-store"
    assert response.headers["content-disposition"].startswith("attachment;")
    assert client.get(download.replace(f"/{item['id']}/", f"/{other_item['id']}/", 1)).status_code == 404

    access(client, "pic")
    assert client.get(R + f"{legal}/{item['id']}").status_code == 403
    assert client.get(download).status_code == 403
    assert client.patch(R + f"customer_sites/{site['id']}", json={"version": site["version"], "address": "Uji"}).status_code == 403

    access(client, "admin")
    unit = create(client, "org_units", code="LEGAL-SCOPE", name="Unit legal QA", kind="cabang")
    create(client, "users", username="legal-scope", name="BD scoped", role="bd",
           password=TEST_PASSWORD, scope_unit_id=unit["id"])
    access(client, "legal-scope")
    assert ok(client.get(R + legal))["items"] == []
    assert client.get(download).status_code == 404


def test_tkdn_letters_link_multiple_verifiers_without_duplicate_actuals(client):
    refs = master(client, "PIK-TKDN")
    tkdn = order(client, refs, "TASK-1")
    second_order = order(client, refs, "TASK-2")
    job = order(client, master(client, "NON-TKDN-ST", False), "TASK-3")
    dates = {"start_on": "2026-08-17", "end_on": "2026-08-21"}
    people = [create(client, "employees", name=f"Verifikator QA {index}") for index in range(2)]
    for name, case in (("bad-order", job), ("bad-dates", tkdn)):
        response = client.post(R + "task_letters", json={
            "order_id": case["id"], "phase": "Opening Meeting", "letter_no": name,
            "subject": name, "issued_on": dates["start_on"],
            **(dates if case == job else dict(dates, end_on="2026-08-16")),
        })
        assert response.status_code == 422

    def new_letter(phase, label):
        return create(client, "task_letters", order_id=tkdn["id"], phase=phase,
                      letter_no=label, subject=phase, issued_on=dates["start_on"], **dates)

    opening = new_letter("Opening Meeting", "QA-OM")
    verification = new_letter("Verifikasi Lapangan", "QA-VL")
    assert ok(client.get(f"/api/orders/{tkdn['id']}/context"))["has_tkdn_letters"]
    assert not ok(client.get(f"/api/orders/{job['id']}/context"))["has_tkdn_letters"]
    duplicate = {key: opening[key] for key in ("order_id", "phase", "letter_no", "subject", "issued_on", *dates)}
    assert client.post(R + "task_letters", json=duplicate).status_code == 409

    def assigned(parent, person):
        return create(client, "assignments", employee_id=person["id"], order_id=parent["id"],
                      assignment_role="Assessor", **dates)

    first, second = [assigned(tkdn, person) for person in people]
    duplicate_person = assigned(tkdn, people[0])
    foreign = assigned(second_order, people[0])
    first = action(client, "assignments", first, "approve")
    first = action(client, "assignments", first, "confirm-work", worked_on=dates["start_on"])
    activity = create(client, "activities", assignment_id=first["id"], work_day=dates["start_on"],
                      hours=4, description="Pengujian jam aktual")
    action(client, "activities", activity, "approve")
    period = {"from": dates["start_on"], "to": dates["end_on"], "person": people[0]["id"]}
    workload = "/api/personnel/actual-workload"
    before = ok(client.get(workload, params=period))

    def members(letter):
        return f"/api/task-letters/{letter['id']}/verifiers"

    def add(letter, assignment):
        return client.post(members(letter), json={"assignment_id": assignment["id"], "version": letter["version"]})

    assert add(opening, foreign).status_code == 422
    opening.update(ok(add(opening, first), 201))
    assert add(opening, duplicate_person).status_code == 409
    opening.update(ok(add(opening, second), 201))
    ok(add(verification, first), 201)
    assert len(ok(client.get(members(opening)))["selected"]) == 2
    assert len(ok(client.get(members(verification)))["selected"]) == 1
    assert client.patch(R + f"assignments/{second['id']}", json={
        "version": second["version"], "order_id": second_order["id"], "product_id": None,
    }).status_code == 409
    assert client.delete(members(opening) + f"/{second['id']}", params={"version": 1}).status_code == 409
    opening.update(ok(client.delete(members(opening) + f"/{second['id']}", params={"version": opening["version"]})))
    assert len(ok(client.get(members(opening)))["selected"]) == 1
    ok(upload(client, "task_letters", opening), 201)
    assert ok(client.get(f"/api/supporting-files/task_letters/{verification['id']}")) == []
    after = ok(client.get(workload, params=period))
    assert after == before
    assert float(after["people"][0]["actual_hours"]) == 4

    access(client, "pic")
    assert ok(client.get(members(opening)))["selected"][0]["id"] == first["id"]
    assert add(opening, second).status_code == 403
    assert upload(client, "task_letters", opening).status_code == 403
