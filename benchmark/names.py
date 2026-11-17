import re


SYNONYMS = {
    ("zip",): ("postal", "code"),
    ("zip", "code"): ("postal", "code"),
    ("zipcode",): ("postal", "code"),
    ("postcode",): ("postal", "code"),
    ("postal", "code"): ("zip", "code"),
    ("email",): ("email", "address"),
    ("email", "address"): ("email",),
    ("mail",): ("email",),
    ("phone",): ("phone", "number"),
    ("phone", "number"): ("telephone",),
    ("telephone",): ("phone",),
    ("mobile",): ("cell", "phone"),
    ("desc",): ("description",),
    ("description",): ("summary",),
    ("summary",): ("description",),
    ("title",): ("heading",),
    ("qty",): ("quantity",),
    ("quantity",): ("qty",),
    ("created",): ("created", "at"),
    ("created", "at"): ("creation", "date"),
    ("created", "on"): ("created", "at"),
    ("updated", "at"): ("modified", "at"),
    ("modified", "at"): ("updated", "at"),
    ("updated",): ("last", "modified"),
    ("modified",): ("updated", "at"),
    ("birthday",): ("date", "of", "birth"),
    ("birth", "date"): ("date", "of", "birth"),
    ("dob",): ("date", "of", "birth"),
    ("url",): ("link",),
    ("link",): ("url",),
    ("href",): ("url",),
    ("website",): ("homepage",),
    ("homepage",): ("website",),
    ("image",): ("picture",),
    ("picture",): ("image",),
    ("photo",): ("image",),
    ("avatar",): ("profile", "image"),
    ("thumbnail",): ("preview", "image"),
    ("price",): ("cost",),
    ("cost",): ("price",),
    ("street",): ("address", "line"),
    ("address",): ("street", "address"),
    ("city",): ("locality",),
    ("state",): ("region",),
    ("province",): ("region",),
    ("country",): ("nation",),
    ("lat",): ("latitude",),
    ("latitude",): ("lat",),
    ("lng",): ("longitude",),
    ("lon",): ("longitude",),
    ("longitude",): ("lng",),
    ("id",): ("identifier",),
    ("identifier",): ("id",),
    ("count",): ("total",),
    ("total",): ("count",),
    ("size",): ("length",),
    ("length",): ("size",),
    ("status",): ("state",),
    ("type",): ("kind",),
    ("kind",): ("type",),
    ("category",): ("group",),
    ("tags",): ("labels",),
    ("labels",): ("tags",),
    ("notes",): ("comments",),
    ("comment",): ("remark",),
    ("message",): ("text",),
    ("text",): ("content",),
    ("body",): ("content",),
    ("content",): ("body",),
    ("user",): ("owner",),
    ("owner",): ("user",),
    ("author",): ("creator",),
    ("creator",): ("author",),
    ("first", "name"): ("given", "name"),
    ("last", "name"): ("family", "name"),
    ("surname",): ("last", "name"),
    ("start",): ("begin",),
    ("end",): ("finish",),
    ("start", "date"): ("begin", "date"),
    ("end", "date"): ("finish", "date"),
    ("start", "time"): ("begin", "time"),
    ("end", "time"): ("finish", "time"),
    ("active",): ("enabled",),
    ("enabled",): ("active",),
    ("is", "active"): ("enabled",),
    ("disabled",): ("inactive",),
    ("version",): ("revision",),
    ("language",): ("locale",),
    ("locale",): ("language",),
    ("score",): ("rating",),
    ("rating",): ("score",),
    ("rank",): ("position",),
    ("position",): ("rank",),
    ("duration",): ("length",),
    ("username",): ("login",),
    ("login",): ("username",),
    ("company",): ("organization",),
    ("organization",): ("company",),
    ("department",): ("division",),
}

PREFIXES = {
    "amount": ("total",),
    "price": ("unit", "total"),
    "cost": ("total", "unit"),
    "count": ("total", "item"),
    "tax": ("total",),
    "discount": ("total",),
    "weight": ("net", "gross"),
    "value": ("total", "current"),
    "balance": ("current", "available"),
    "fee": ("total", "service"),
    "quantity": ("total",),
    "duration": ("total",),
    "distance": ("total",),
    "revenue": ("total", "net"),
    "income": ("net", "gross"),
    "name": ("display", "full"),
}


NOT_A_PARENT = {
    "is", "has", "can", "should", "created", "updated", "modified", "deleted", "last", "first", "total", "max",
    "min", "num", "number", "date", "time", "start", "end", "next", "prev", "previous", "current", "new", "old",
    "default", "primary", "secondary", "full", "display", "short", "long", "unit", "net", "gross", "avg",
    "average", "count", "id", "x", "allow", "enable", "enabled", "use", "include", "show",
}

GROUP_PARENTS = ("details", "info", "attributes", "meta")


RESOURCES = {
    "users": "customers", "user": "customer",
    "customers": "clients", "customer": "client",
    "accounts": "profiles", "account": "profile",
    "profiles": "accounts", "profile": "account",
    "members": "users", "member": "user",
    "orders": "purchases", "order": "purchase",
    "items": "products", "item": "product",
    "products": "items", "product": "item",
    "pets": "animals", "pet": "animal",
    "posts": "articles", "post": "article",
    "articles": "posts", "article": "post",
    "comments": "replies", "comment": "reply",
    "messages": "texts", "message": "text",
    "events": "activities", "event": "activity",
    "files": "documents", "file": "document",
    "documents": "files", "document": "file",
    "images": "photos", "image": "photo",
    "photos": "images", "photo": "image",
    "groups": "teams", "group": "team",
    "teams": "groups", "team": "group",
    "projects": "workspaces", "project": "workspace",
    "tasks": "jobs", "task": "job",
    "jobs": "tasks", "job": "task",
    "invoices": "bills", "invoice": "bill",
    "payments": "transactions", "payment": "transaction",
    "transactions": "payments", "transaction": "payment",
    "tags": "labels", "tag": "label",
    "categories": "topics", "category": "topic",
    "locations": "places", "location": "place",
    "places": "locations", "place": "location",
    "cities": "towns", "city": "town",
    "books": "titles", "book": "title",
    "authors": "writers", "author": "writer",
    "stores": "shops", "store": "shop",
    "shops": "stores", "shop": "store",
    "employees": "workers", "employee": "worker",
    "companies": "organizations", "company": "organization",
    "organizations": "companies", "organization": "company",
    "repos": "repositories", "repositories": "repos",
    "issues": "tickets", "issue": "ticket",
    "tickets": "issues", "ticket": "issue",
    "versions": "releases", "version": "release",
    "releases": "versions", "release": "version",
    "reports": "summaries", "report": "summary",
    "settings": "preferences", "preferences": "settings",
    "quotes": "offers", "quote": "offer",
    "stations": "stops", "station": "stop",
    "routes": "lines", "route": "line",
    "vehicles": "cars", "vehicle": "car",
    "games": "matches", "game": "match",
    "players": "athletes", "player": "athlete",
    "songs": "tracks", "song": "track",
    "tracks": "songs", "track": "song",
    "albums": "records", "album": "record",
    "movies": "films", "movie": "film",
    "recipes": "dishes", "recipe": "dish",
    "countries": "nations", "country": "nation",
    "rates": "prices", "rate": "price",
    "sources": "feeds", "source": "feed",
    "stories": "articles", "story": "article",
    "records": "entries", "record": "entry",
    "entries": "records", "entry": "record",
    "devices": "machines", "device": "machine",
    "metrics": "stats", "stats": "metrics",
    "apis": "services", "api": "service",
    "services": "apis", "service": "api",
    "providers": "vendors", "provider": "vendor",
    "vendors": "suppliers", "vendor": "supplier",
}


UNRELATED = {
    "string": (
        ("tracking", "number"), ("referral", "code"), ("marketing", "channel"), ("shipping", "carrier"),
        ("coupon", "code"), ("vat", "number"), ("iban",), ("license", "plate"), ("barcode",), ("color", "hex"),
    ),
    "integer": (
        ("loyalty", "points"), ("page", "views"), ("warranty", "months"), ("floor", "level"), ("seat", "number"),
        ("api", "quota"), ("login", "attempts"), ("shoe", "size"), ("fleet", "size"), ("stock", "level"),
    ),
    "number": (
        ("carbon", "footprint"), ("exchange", "rate"), ("battery", "level"), ("humidity",), ("altitude",),
        ("discount", "rate"), ("risk", "score"), ("shipping", "weight"), ("temperature",), ("vat", "rate"),
    ),
    "boolean": (
        ("newsletter", "opt", "in"), ("is", "archived"), ("gift", "wrap"), ("two", "factor", "enabled"),
        ("is", "verified"), ("has", "warranty"), ("is", "featured"), ("auto", "renew"), ("is", "public"),
        ("dark", "mode"),
    ),
    "array": (("badges",), ("attachments",), ("shipping", "zones"), ("audit", "trail"), ("coupons",)),
    "object": (("shipping", "preferences"), ("audit", "info"), ("geo", "point"), ("billing", "profile")),
}

PERSON_NAME_WORDS = {
    "full", "display", "customer", "contact", "owner", "author", "person", "member", "employee", "client",
    "sender", "recipient", "holder", "buyer", "seller", "driver", "patient", "student", "teacher",
}

TYPE_CHANGES = {"string": "integer", "integer": "string", "number": "string", "boolean": "string"}


SNAKE, CAMEL, KEBAB, SINGLE = "snake", "camel", "kebab", "single"

_CAMEL_HUMP = re.compile(r"[a-z0-9][A-Z]")


_WORD_BOUNDARY = re.compile(r"(?<=[a-z0-9])(?=[A-Z])|(?<=[A-Z])(?=[A-Z][a-z])")
_NON_ALNUM = re.compile(r"[^A-Za-z0-9]+")


def words(name):
    return tuple(w.lower() for w in _NON_ALNUM.split(_WORD_BOUNDARY.sub(" ", name)) if w)


def name_style(name):
    if "_" in name.strip("_"):
        return SNAKE
    if "-" in name.strip("-"):
        return KEBAB
    if _CAMEL_HUMP.search(name):
        return CAMEL
    return SINGLE


def render(word_tuple, style):
    if style == CAMEL:
        return word_tuple[0] + "".join(w[:1].upper() + w[1:] for w in word_tuple[1:])
    if style == KEBAB:
        return "-".join(word_tuple)
    return "_".join(word_tuple)


def dominant_style(names):
    styles = [name_style(n) for n in names]
    return CAMEL if styles.count(CAMEL) > styles.count(SNAKE) else SNAKE


def opposite_style(style):
    return SNAKE if style == CAMEL else CAMEL


def singular(word):
    if word.endswith("ies"):
        return word[:-3] + "y"
    if word.endswith("sses") or word.endswith("xes"):
        return word[:-2]
    if word.endswith("s") and not word.endswith("ss"):
        return word[:-1]
    return word


def singular_rename(old_word, new_word):
    old_one = singular(old_word)
    if old_one != old_word and old_one in RESOURCES:
        return old_one, RESOURCES[old_one]
    return old_one, singular(new_word)
