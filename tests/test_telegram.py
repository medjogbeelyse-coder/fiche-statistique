import os
import unittest
from datetime import date, datetime, timezone
from types import SimpleNamespace
from unittest.mock import patch

os.environ.setdefault("DATABASE_URL", "sqlite:////tmp/fiche-statistique-telegram-tests.db")
os.environ.setdefault("SECRET_KEY", "test-secret")
os.environ.setdefault("CRON_SECRET", "test-cron-secret")

import app as hotel_app


class TelegramIntegrationTests(unittest.TestCase):
    def test_postgres_url_uses_installed_psycopg2_driver(self):
        self.assertEqual(
            hotel_app.normaliser_url_base_donnees("postgresql+psycopg://host/db"),
            "postgresql+psycopg2://host/db"
        )
        self.assertEqual(
            hotel_app.normaliser_url_base_donnees("postgres://host/db"),
            "postgresql://host/db"
        )

    def setUp(self):
        hotel_app.app.config.update(TESTING=True)
        with hotel_app.app.app_context():
            hotel_app.db.create_all()
            hotel_app.TelegramMonthlyDispatch.query.delete()
            hotel_app.FicheClient.query.delete()
            hotel_app.db.session.commit()

    def test_new_client_notification_contains_full_client_record(self):
        fiche = SimpleNamespace(
            id=42, nom="TESTNOM", prenom="TESTPRENOM", nationalite="Niger",
            date_naissance="01/01/1990", lieu_naissance="Maradi",
            profession="Commerçant", telephone="90000000",
            domicile_habituel="Niamey", provenance="Zinder",
            destination="Maradi", mode_transport="Voiture",
            immatriculation="TEST-123", type_piece="Passeport",
            num_piece="TEST-ID-987", date_delivrance="02/02/2020",
            lieu_delivrance="Niamey", chambre_num="03",
            hotel="PRESTIGE ANNEXE", gerant="Test",
            date_arrivee=date(2026, 10, 5), date_depart=date(2026, 10, 8)
        )
        with patch.object(hotel_app, "telegram_envoyer_message") as send_message:
            hotel_app.telegram_notifier_nouvelle_fiche(fiche)

        message = send_message.call_args.args[0]
        for value in ("TESTNOM", "TESTPRENOM", "TEST-ID-987", "90000000", "Maradi", "TEST-123"):
            self.assertIn(value, message)

    def test_monthly_report_sends_only_previous_month_records_and_is_idempotent(self):
        debut = datetime(2026, 10, 1, 0, 0, 0)
        fin = datetime(2026, 11, 1, 0, 0, 0)
        debut_local = datetime(2026, 10, 1, 0, 0, 0, tzinfo=timezone.utc)

        with hotel_app.app.app_context():
            hotel_app.db.session.add_all([
                hotel_app.FicheClient(nom="OCTOBRE-1", date_creation=datetime(2026, 10, 4, 10)),
                hotel_app.FicheClient(nom="OCTOBRE-2", date_creation=datetime(2026, 10, 20, 10)),
                hotel_app.FicheClient(nom="SEPTEMBRE", date_creation=datetime(2026, 9, 20, 10)),
                hotel_app.FicheClient(nom="NOVEMBRE", date_creation=datetime(2026, 11, 2, 10)),
            ])
            hotel_app.db.session.commit()

        fake_pdf = SimpleNamespace(output=lambda: b"%PDF-test")
        with patch.object(hotel_app, "mois_precedent_intervalle_utc", return_value=(debut, fin, debut_local)), \
             patch.object(hotel_app, "telegram_envoyer_message") as send_message, \
             patch.object(hotel_app, "telegram_envoyer_pdf") as send_pdf, \
             patch.object(hotel_app, "generer_pdf_individuel", return_value=fake_pdf):
            client = hotel_app.app.test_client()
            headers = {"Authorization": "Bearer test-cron-secret"}
            response = client.get("/api/telegram/monthly-report", headers=headers)
            self.assertEqual(response.status_code, 200)
            self.assertEqual(response.get_json()["fiches_envoyees"], 2)
            self.assertEqual(send_pdf.call_count, 2)

            second_response = client.get("/api/telegram/monthly-report", headers=headers)
            self.assertEqual(second_response.status_code, 200)
            self.assertEqual(second_response.get_json()["message"], "Rapport déjà envoyé")
            self.assertEqual(send_pdf.call_count, 2)

    def test_monthly_report_rejects_missing_cron_secret(self):
        response = hotel_app.app.test_client().get("/api/telegram/monthly-report")
        self.assertEqual(response.status_code, 401)


if __name__ == "__main__":
    unittest.main()
