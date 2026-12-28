(fn_item name: [(identifier) (raw_identifier)] @name) @item
(struct_item name: [(identifier) (raw_identifier)] @name) @item
(enum_item name: [(identifier) (raw_identifier)] @name) @item
(trait_item name: [(identifier) (raw_identifier)] @name) @item
(type_item name: [(identifier) (raw_identifier)] @name) @item
(const_item name: [(identifier) (raw_identifier)] @name) @item
(service_item name: [(identifier) (raw_identifier)] @name) @item
(layer_item name: [(identifier) (raw_identifier)] @name) @item
(bundle_item name: [(identifier) (raw_identifier)] @name) @item
(impl_item
  "impl" @context
  trait: (type_path) @name
  "for" @context
  type: (_) @context.extra) @item
(namespace_item [(identifier) (raw_identifier)] @name) @item
(test_item (string) @name) @item
