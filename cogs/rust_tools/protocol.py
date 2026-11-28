"""The Rust+ protobuf fields used by this cog (see the protocol reference in README.md)."""

from functools import lru_cache


@lru_cache(maxsize=1)
def message_types():
    from google.protobuf import descriptor_pb2, descriptor_pool, message_factory

    field = descriptor_pb2.FieldDescriptorProto
    schema = descriptor_pb2.FileDescriptorProto(name="discord_rust_plus.proto", syntax="proto3")

    def message(type_name, **fields):
        model = schema.message_type.add(name=type_name)
        for key, (number, kind) in fields.items():
            repeated = kind.startswith("*")
            kind = kind.lstrip("*")
            entry = model.field.add(name=key, number=number)
            entry.label = field.LABEL_REPEATED if repeated else field.LABEL_OPTIONAL
            if kind.isupper():
                entry.type = getattr(field, f"TYPE_{kind}")
            else:
                entry.type = field.TYPE_MESSAGE
                entry.type_name = f".{kind}"

    message("Empty")
    message("Text", message=(1, "STRING"))
    message("Toggle", value=(1, "BOOL"))
    message("Info", name=(1, "STRING"), map_name=(4, "STRING"), size=(5, "UINT32"),
            wipe=(6, "UINT32"), players=(7, "UINT32"), capacity=(8, "UINT32"), queued=(9, "UINT32"))
    message("GameTime", sunrise=(3, "FLOAT"), sunset=(4, "FLOAT"), hour=(5, "FLOAT"))
    message("GameMap", image=(3, "BYTES"))
    message("TeamMember", steam_id=(1, "UINT64"), name=(2, "STRING"), x=(3, "FLOAT"), y=(4, "FLOAT"),
            online=(5, "BOOL"), alive=(7, "BOOL"))
    message("Team", leader=(1, "UINT64"), members=(2, "*TeamMember"))
    message("ChatLine", steam_id=(1, "UINT64"), name=(2, "STRING"), message=(3, "STRING"), time=(5, "UINT32"))
    message("Chat", messages=(1, "*ChatLine"))
    message("ChatEvent", line=(1, "ChatLine"))
    message("Item", item_id=(1, "INT32"), count=(2, "INT32"), blueprint=(3, "BOOL"))
    message("DeviceState", value=(1, "BOOL"), items=(2, "*Item"), capacity=(3, "INT32"),
            protected=(4, "BOOL"), expiry=(5, "UINT32"))
    message("Device", type=(1, "INT32"), state=(3, "DeviceState"))
    message("DeviceEvent", id=(1, "UINT64"), state=(2, "DeviceState"))
    message("SaleOrder", item_id=(1, "INT32"), quantity=(2, "INT32"), currency_id=(3, "INT32"),
            cost=(4, "INT32"), stock=(5, "INT32"), blueprint=(6, "BOOL"), currency_blueprint=(7, "BOOL"))
    message("Marker", type=(2, "INT32"), x=(3, "FLOAT"), y=(4, "FLOAT"), name=(11, "STRING"),
            sold_out=(12, "BOOL"), orders=(13, "*SaleOrder"))
    message("Markers", items=(1, "*Marker"))
    message("ClanLine", name=(2, "STRING"), message=(3, "STRING"), time=(4, "INT64"))
    message("ClanChat", messages=(1, "*ClanLine"))

    message("Request", seq=(1, "UINT32"), player_id=(2, "UINT64"), player_token=(3, "INT32"),
            entity_id=(4, "UINT64"), info=(8, "Empty"), time=(9, "Empty"), map=(10, "Empty"),
            team=(11, "Empty"), chat=(12, "Empty"), send=(13, "Text"), device=(14, "Empty"),
            switch=(15, "Toggle"), markers=(18, "Empty"), clan_chat=(23, "Empty"), clan_send=(24, "Text"))
    message("Response", seq=(1, "UINT32"), success=(4, "Empty"), error=(5, "Text"), info=(6, "Info"),
            time=(7, "GameTime"), map=(8, "GameMap"), team=(9, "Team"), chat=(10, "Chat"),
            device=(11, "Device"), markers=(13, "Markers"), clan_chat=(16, "ClanChat"))
    message("Broadcast", team_chat=(5, "ChatEvent"), device=(6, "DeviceEvent"))
    message("Envelope", response=(1, "Response"), broadcast=(2, "Broadcast"))

    pool = descriptor_pool.DescriptorPool()
    pool.Add(schema)
    request = message_factory.GetMessageClass(pool.FindMessageTypeByName("Request"))
    envelope = message_factory.GetMessageClass(pool.FindMessageTypeByName("Envelope"))
    return request, envelope
