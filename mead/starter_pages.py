"""The draft pages of a new site. Nothing here is public before an approval.

Square brackets mark what the association must write itself.
"""

from mead.models import Kind, MenuLocation, PageKey, Publication, Revision, db

HEADER, FOOTER, BOTH = MenuLocation.HEADER, MenuLocation.FOOTER, MenuLocation.BOTH

# key, menu, {language: (title, HTML text)}
STARTER_PAGES = (
    (PageKey.HOME, MenuLocation.NONE, {
        "fr": ("Bienvenue", "<p>[Présentez l'association en deux ou trois phrases : qui vous êtes, pour qui, et où.]</p>"),
        "en": ("Welcome", "<p>[Present the association in two or three sentences: who you are, for whom, and where.]</p>"),
        "de": ("Willkommen", "<p>[Stellen Sie den Verein in zwei oder drei Sätzen vor: wer Sie sind, für wen und wo.]</p>"),
    }),
    (PageKey.ABOUT, HEADER, {
        "fr": ("À propos", "<h2>Notre objet</h2><p>[Décrivez le but de l'association.]</p><h2>Notre histoire</h2><p>[Racontez la création et les grandes étapes.]</p>"),
        "en": ("About us", "<h2>Our purpose</h2><p>[Describe the purpose of the association.]</p><h2>Our history</h2><p>[Tell how the association started and its main steps.]</p>"),
        "de": ("Über uns", "<h2>Unser Zweck</h2><p>[Beschreiben Sie den Zweck des Vereins.]</p><h2>Unsere Geschichte</h2><p>[Erzählen Sie von der Gründung und den wichtigsten Etappen.]</p>"),
    }),
    (PageKey.ACTIVITIES, HEADER, {
        "fr": ("Activités", "<p>[Présentez les groupes, les projets et les activités régulières, avec les horaires.]</p>"),
        "en": ("Activities", "<p>[Present the groups, the projects and the regular activities, with their times.]</p>"),
        "de": ("Aktivitäten", "<p>[Stellen Sie Gruppen, Projekte und regelmäßige Aktivitäten mit Uhrzeiten vor.]</p>"),
    }),
    (PageKey.EVENTS, HEADER, {
        "fr": ("Événements", "<p>Retrouvez nos prochains rendez-vous.</p>"),
        "en": ("Events", "<p>Find our next events here.</p>"),
        "de": ("Veranstaltungen", "<p>Hier finden Sie unsere nächsten Termine.</p>"),
    }),
    (PageKey.NEWS, HEADER, {
        "fr": ("Actualités", "<p>Les communiqués et les nouvelles de l'association.</p>"),
        "en": ("News", "<p>Press releases and news from the association.</p>"),
        "de": ("Aktuelles", "<p>Mitteilungen und Neuigkeiten aus dem Verein.</p>"),
    }),
    (PageKey.MEMBERSHIP, HEADER, {
        "fr": ("Adhérer", "<p>[Décrivez les avantages et la cotisation.]</p><p>Pour demander votre adhésion, écrivez-nous par e-mail.</p>"),
        "en": ("Become a member", "<p>[Describe the benefits and the membership fee.]</p><p>To ask for membership, write us an email.</p>"),
        "de": ("Mitglied werden", "<p>[Beschreiben Sie die Vorteile und den Mitgliedsbeitrag.]</p><p>Um die Mitgliedschaft zu beantragen, schreiben Sie uns eine E-Mail.</p>"),
    }),
    (PageKey.DONATE, HEADER, {
        "fr": ("Faire un don", "<p>[Expliquez à quoi servent les dons, et si l'association peut délivrer un reçu fiscal.]</p>"),
        "en": ("Donate", "<p>[Explain how you use donations, and if the association can issue a tax receipt.]</p>"),
        "de": ("Spenden", "<p>[Erklären Sie, wofür Spenden verwendet werden und ob der Verein eine Spendenquittung ausstellen kann.]</p>"),
    }),
    (PageKey.DOCUMENTS, FOOTER, {
        "fr": ("Documents", "<p>Les documents officiels de l'association, à télécharger.</p>"),
        "en": ("Downloads", "<p>The official documents of the association, to download.</p>"),
        "de": ("Downloads", "<p>Die offiziellen Dokumente des Vereins zum Herunterladen.</p>"),
    }),
    (PageKey.CONTACT, BOTH, {
        "fr": ("Contact", "<p>Une question ? Écrivez-nous.</p>"),
        "en": ("Contact", "<p>Do you have a question? Write to us.</p>"),
        "de": ("Kontakt", "<p>Haben Sie eine Frage? Schreiben Sie uns.</p>"),
    }),
    (PageKey.IMPRINT, FOOTER, {
        "fr": ("Mentions légales", "<p>Informations légales selon le § 5 DDG.</p>"),
        "en": ("Legal notice", "<p>Legal information according to § 5 DDG.</p>"),
        "de": ("Impressum", "<p>Angaben gemäß § 5 DDG.</p>"),
    }),
    (PageKey.PRIVACY, FOOTER, {
        "fr": ("Protection des données",
               ("<h2>Formulaire de contact</h2><p>Nous enregistrons votre nom, votre adresse e-mail et votre message pour vous répondre. Pour bloquer les robots, le serveur garde votre adresse IP en mémoire pendant une heure au plus. [Indiquez la durée de conservation et la base légale.]</p>"
               "<h2>Cookies</h2><p>Le site utilise un seul cookie, nécessaire à son fonctionnement : il protège le formulaire et garde la langue que vous choisissez. Il n'y a aucun cookie publicitaire ni de mesure d'audience.</p>"
               "<h2>Statistiques</h2><p>Le site compte le nombre de vues de chaque page. Ce compteur ne contient aucune donnée personnelle.</p>"
               "<h2>Hébergement</h2><p>[Nommez l'hébergeur, son pays, et la durée de conservation de ses journaux.]</p>"
               "<h2>Vos droits</h2><p>Vous pouvez demander l'accès à vos données, leur correction ou leur suppression. Vous pouvez aussi saisir une autorité de protection des données.</p>")),
        "en": ("Privacy policy",
               ("<h2>Contact form</h2><p>We store your name, your email address and your message to reply to you. To block robots, the server keeps your IP address in memory for one hour at most. [State the storage period and the legal basis.]</p>"
               "<h2>Cookies</h2><p>The site uses one cookie that it needs to work: it protects the form and keeps the language that you choose. There is no advertising or analytics cookie.</p>"
               "<h2>Statistics</h2><p>The site counts the views of each page. This counter holds no personal data.</p>"
               "<h2>Hosting</h2><p>[Name the hosting company, its country, and how long it keeps its logs.]</p>"
               "<h2>Your rights</h2><p>You can ask to see, correct or delete your data. You can also complain to a data protection authority.</p>")),
        "de": ("Datenschutzerklärung",
               ("<h2>Kontaktformular</h2><p>Wir speichern Ihren Namen, Ihre E-Mail-Adresse und Ihre Nachricht, um Ihnen zu antworten. Um Bots abzuwehren, hält der Server Ihre IP-Adresse höchstens eine Stunde im Arbeitsspeicher. [Nennen Sie die Speicherdauer und die Rechtsgrundlage.]</p>"
               "<h2>Cookies</h2><p>Die Website verwendet ein einziges, technisch notwendiges Cookie: Es schützt das Formular und merkt sich die von Ihnen gewählte Sprache. Es gibt keine Werbe- oder Analyse-Cookies.</p>"
               "<h2>Statistik</h2><p>Die Website zählt die Aufrufe jeder Seite. Dieser Zähler enthält keine personenbezogenen Daten.</p>"
               "<h2>Hosting</h2><p>[Nennen Sie den Hosting-Anbieter, sein Land und die Speicherdauer der Server-Logs.]</p>"
               "<h2>Ihre Rechte</h2><p>Sie können Auskunft über Ihre Daten sowie deren Berichtigung oder Löschung verlangen. Sie können sich auch bei einer Datenschutzbehörde beschweren.</p>")),
    }),
)  # fmt: skip


def add_starter_pages(settings, user):
    """Add the pages as drafts, and point the home page buttons at two of them."""
    pages = {}
    for position, (key, menu, texts) in enumerate(STARTER_PAGES, start=1):
        pages[key] = Publication(
            kind=Kind.PAGE.value,
            key=key.value,
            slug=key.value,
            menu_location=menu.value,
            menu_position=position * 10,
            revisions=[
                Revision(
                    title={language: text[0] for language, text in texts.items()},
                    content={language: text[1] for language, text in texts.items()},
                    updated_by_id=user.id,
                )
            ],
        )
    db.session.add_all(pages.values())
    db.session.flush()
    settings.primary_action_id = pages[PageKey.MEMBERSHIP].id
    settings.secondary_action_id = pages[PageKey.DONATE].id
