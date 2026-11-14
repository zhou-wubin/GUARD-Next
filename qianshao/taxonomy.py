"""标签词典。运营可以直接改这里，改完后下一次打标生效。

词条写法：
- 中文词条按子串匹配；
- 拉丁字母词条按整词匹配、不区分大小写和重音，自动允许复数 s；
- 末尾带 * 的拉丁词条按前缀匹配，例如 "kidnap*" 能匹配 kidnapped / kidnapping。
同一位置有多个词条可匹配时取最长的，所以「南苏丹」不会再被算成「苏丹」。
"""

import copy
import re
import unicodedata

# ---------------------------------------------------------------- 国家
# (ISO3, 中文名, 中文别名, 英 / 法 / 葡文名)
_COUNTRIES = [
    ("DZA", "阿尔及利亚", [], ["Algeria", "Algerian", "Algérie"]),
    ("AGO", "安哥拉", [], ["Angola", "Angolan*"]),
    ("BEN", "贝宁", [], ["Benin", "Bénin"]),
    ("BWA", "博茨瓦纳", [], ["Botswana"]),
    ("BFA", "布基纳法索", [], ["Burkina Faso", "Burkinabe"]),
    ("BDI", "布隆迪", [], ["Burundi"]),
    ("CPV", "佛得角", [], ["Cape Verde", "Cabo Verde", "Cap-Vert"]),
    ("CMR", "喀麦隆", [], ["Cameroon", "Cameroun"]),
    ("CAF", "中非共和国", [], ["Central African Republic", "Centrafrique", "République centrafricaine"]),
    ("TCD", "乍得", [], ["Chad", "Tchad"]),
    ("COM", "科摩罗", [], ["Comoros", "Comores"]),
    ("COD", "刚果（金）", ["刚果金", "刚果民主共和国", "刚果(金)", "民主刚果"],
     ["DR Congo", "DRC", "D.R. Congo", "Democratic Republic of the Congo", "Democratic Republic of Congo",
      "Congo-Kinshasa", "RDC", "République démocratique du Congo", "República Democrática do Congo"]),
    ("COG", "刚果（布）", ["刚果布", "刚果共和国", "刚果(布)"],
     ["Republic of the Congo", "Republic of Congo", "Congo-Brazzaville", "Congo Brazzaville", "Congo-Brazza",
      "République du Congo", "República do Congo"]),
    ("CIV", "科特迪瓦", [], ["Ivory Coast", "Côte d'Ivoire", "Ivorian", "Ivoirien*", "Costa do Marfim"]),
    ("DJI", "吉布提", [], ["Djibouti"]),
    ("EGY", "埃及", [], ["Egypt", "Egyptian", "Égypte"]),
    ("GNQ", "赤道几内亚", [], ["Equatorial Guinea", "Guinée équatoriale"]),
    ("ERI", "厄立特里亚", [], ["Eritrea", "Érythrée"]),
    ("SWZ", "埃斯瓦蒂尼", ["斯威士兰"], ["Eswatini", "Swaziland"]),
    ("ETH", "埃塞俄比亚", [], ["Ethiopia", "Ethiopian", "Éthiopie"]),
    ("GAB", "加蓬", [], ["Gabon", "Gabonese"]),
    ("GMB", "冈比亚", [], ["Gambia", "Gambie"]),
    ("GHA", "加纳", [], ["Ghana", "Ghanaian"]),
    ("GIN", "几内亚", [], ["Guinea", "Guinée", "Guinean"]),
    ("GNB", "几内亚比绍", [], ["Guinea-Bissau", "Guinée-Bissau", "Guiné-Bissau"]),
    ("KEN", "肯尼亚", [], ["Kenya", "Kenyan", "Quénia"]),
    ("LSO", "莱索托", [], ["Lesotho"]),
    ("LBR", "利比里亚", [], ["Liberia", "Liberian"]),
    ("LBY", "利比亚", [], ["Libya", "Libyan", "Libye"]),
    ("MDG", "马达加斯加", [], ["Madagascar", "Malagasy"]),
    ("MWI", "马拉维", [], ["Malawi", "Malawian"]),
    ("MLI", "马里", [], ["Mali", "Malian"]),
    ("MRT", "毛里塔尼亚", [], ["Mauritania", "Mauritanie"]),
    ("MUS", "毛里求斯", [], ["Mauritius"]),
    ("MAR", "摩洛哥", [], ["Morocco", "Moroccan", "Maroc", "Marocain*", "Marrocos"]),
    ("MOZ", "莫桑比克", [], ["Mozambique", "Mozambican", "Moçambique", "Moçambican*"]),
    ("NAM", "纳米比亚", [], ["Namibia", "Namibian", "Namibie"]),
    ("NER", "尼日尔", [], ["Niger", "Nigerien"]),
    ("NGA", "尼日利亚", [], ["Nigeria", "Nigerian", "Nigéria"]),
    ("RWA", "卢旺达", [], ["Rwanda", "Rwandan"]),
    ("STP", "圣多美和普林西比", [], ["São Tomé and Príncipe", "Sao Tome"]),
    ("SEN", "塞内加尔", [], ["Senegal", "Senegalese", "Sénégal"]),
    ("SYC", "塞舌尔", [], ["Seychelles"]),
    ("SLE", "塞拉利昂", [], ["Sierra Leone"]),
    ("SOM", "索马里", [], ["Somalia", "Somali", "Somalie"]),
    ("ZAF", "南非", [], ["South Africa", "South African", "Afrique du Sud", "África do Sul", "sul-african*"]),
    ("SSD", "南苏丹", [], ["South Sudan", "Soudan du Sud"]),
    ("SDN", "苏丹", [], ["Sudan", "Sudanese", "Soudan"]),
    ("TZA", "坦桑尼亚", [], ["Tanzania", "Tanzanian", "Tanzanie"]),
    ("TGO", "多哥", [], ["Togo", "Togolese"]),
    ("TUN", "突尼斯", [], ["Tunisia", "Tunisian", "Tunisie"]),
    ("UGA", "乌干达", [], ["Uganda", "Ugandan", "Ouganda"]),
    ("ZMB", "赞比亚", [], ["Zambia", "Zambian", "Zambie"]),
    ("ZWE", "津巴布韦", [], ["Zimbabwe", "Zimbabwean", "Zimbabué"]),
]
COUNTRY_ZH = {iso: zh for iso, zh, _, _ in _COUNTRIES}
COUNTRY_TERMS = {iso: [zh, *zh_alias, *names] for iso, zh, zh_alias, names in _COUNTRIES}

# 两国共用的叫法：单写「Congo / Congolais」时两个刚果都有可能。
# 打标时先看信源所在国，再看文中其他线索（如 Brazzaville、Kinshasa），都没有时取列表里的第一个。
AMBIGUOUS_COUNTRIES = {"Congo": ["COD", "COG"]}
AMBIGUOUS_TERMS = {"Congo": ["Congo", "Congolese", "Congolais*"]}

# ---------------------------------------------------------------- 地名（归一键 → 国家）
# 地名同时用于判断国家和事件聚类；归一键统一用英文。
_PLACES = [
    ("Nairobi", "KEN", "内罗毕", []), ("Mombasa", "KEN", "蒙巴萨", []), ("Naivasha", "KEN", "奈瓦沙", []),
    ("Lake Naivasha", "KEN", "奈瓦沙湖", []), ("Nakuru", "KEN", "纳库鲁", []), ("Kedong", "KEN", "", []),
    ("Kisumu", "KEN", "基苏木", []), ("Lamu", "KEN", "拉穆", []), ("JKIA", "KEN", "乔莫·肯雅塔国际机场", ["Jomo Kenyatta International Airport"]),
    ("Kinshasa", "COD", "金沙萨", []), ("Lubumbashi", "COD", "卢本巴希", []), ("Kolwezi", "COD", "科卢韦齐", []),
    ("Ituri", "COD", "伊图里", []), ("Djugu", "COD", "朱古", []), ("Bunia", "COD", "布尼亚", []),
    ("South Kivu", "COD", "南基伍", ["Sud-Kivu"]), ("North Kivu", "COD", "北基伍", ["Nord-Kivu"]),
    ("Goma", "COD", "戈马", []), ("Bukavu", "COD", "布卡武", []), ("Katanga", "COD", "加丹加", []),
    ("Haut-Katanga", "COD", "上加丹加", ["Upper Katanga"]), ("Lualaba", "COD", "卢阿拉巴", []),
    ("Mukera", "COD", "穆克拉", []), ("Shabunda", "COD", "沙本达", []), ("Fizi", "COD", "菲齐", []),
    ("Mwenga", "COD", "姆文加", []), ("Kasai", "COD", "开赛", []), ("Rutshuru", "COD", "鲁丘鲁", []),
    ("Niger State", "NGA", "尼日尔州", []), ("Kebbi", "NGA", "凯比州", []), ("Plateau State", "NGA", "高原州", []),
    ("Zamfara", "NGA", "赞法拉州", []), ("Borno", "NGA", "博尔诺州", []),
    ("Takoradi", "GHA", "塔科拉迪", []), ("Lilongwe", "MWI", "利隆圭", []), ("Blantyre", "MWI", "布兰太尔", []),
    ("Lusaka", "ZMB", "卢萨卡", []), ("Copperbelt", "ZMB", "铜带", ["Copper Belt"]), ("Kitwe", "ZMB", "基特韦", []),
    ("Ndola", "ZMB", "恩多拉", []), ("Chingola", "ZMB", "钦戈拉", []), ("Solwezi", "ZMB", "索卢韦齐", []),
    ("Chambishi", "ZMB", "谦比希", []),
    ("Johannesburg", "ZAF", "约翰内斯堡", []), ("Cape Town", "ZAF", "开普敦", []), ("Durban", "ZAF", "德班", []),
    ("Pretoria", "ZAF", "比勒陀利亚", []), ("Gauteng", "ZAF", "豪登", []), ("KwaZulu-Natal", "ZAF", "夸祖鲁-纳塔尔", []),
    ("Accra", "GHA", "阿克拉", []), ("Kumasi", "GHA", "库马西", []), ("Tema", "GHA", "特马", []), ("Obuasi", "GHA", "奥布阿西", []),
    ("Lagos", "NGA", "拉各斯", []), ("Abuja", "NGA", "阿布贾", []), ("Kano", "NGA", "卡诺", []),
    ("Port Harcourt", "NGA", "哈科特港", []), ("Niger Delta", "NGA", "尼日尔三角洲", []),
    ("Dar es Salaam", "TZA", "达累斯萨拉姆", []), ("Dodoma", "TZA", "多多马", []),
    ("Zanzibar", "TZA", "桑给巴尔", ["Unguja"]), ("Arusha", "TZA", "阿鲁沙", []), ("Mwanza", "TZA", "姆万扎", []),
    ("Tanga", "TZA", "", []), ("Mtwara", "TZA", "姆特瓦拉", []), ("Bagamoyo", "TZA", "巴加莫约", []),
    ("Mbeya", "TZA", "姆贝亚", []), ("Morogoro", "TZA", "莫罗戈罗", []), ("Kigoma", "TZA", "基戈马", []),
    ("Geita", "TZA", "盖塔", []), ("Kahama", "TZA", "卡哈马", []), ("Shinyanga", "TZA", "希尼安加", []),
    ("Mererani", "TZA", "梅雷拉尼", []),
    ("Addis Ababa", "ETH", "亚的斯亚贝巴", []),
    ("Cairo", "EGY", "开罗", []), ("Suez", "EGY", "苏伊士", []),
    ("Casablanca", "MAR", "卡萨布兰卡", []), ("Rabat", "MAR", "拉巴特", []), ("Tangier", "MAR", "丹吉尔", ["Tanger"]),
    ("Tanger Med", "MAR", "丹吉尔地中海港", ["Tanger-Med", "Tangier Med"]), ("Marrakech", "MAR", "马拉喀什", ["Marrakesh"]),
    ("Agadir", "MAR", "阿加迪尔", []), ("Kenitra", "MAR", "盖尼特拉", []), ("Nador", "MAR", "纳祖尔", []),
    ("Jorf Lasfar", "MAR", "", []), ("Khouribga", "MAR", "胡里卜盖", []), ("Safi", "MAR", "萨菲", []),
    ("Maputo", "MOZ", "马普托", []), ("Cabo Delgado", "MOZ", "德尔加杜角", []),
    # 单写 Tete 会撞上法语 tête 和人名（安哥拉外长 Tete António），只收带上下文的写法
    ("Beira", "MOZ", "", []), ("Nacala", "MOZ", "纳卡拉", []),
    ("Tete Province", "MOZ", "太特省", ["província de Tete", "cidade de Tete"]), ("Moatize", "MOZ", "莫阿蒂泽", []),
    ("Matola", "MOZ", "马托拉", []), ("Nampula", "MOZ", "楠普拉", []), ("Quelimane", "MOZ", "克利马内", []),
    ("Inhambane", "MOZ", "伊尼扬巴内", []), ("Sofala", "MOZ", "索法拉", []), ("Zambezia", "MOZ", "赞比西亚", []),
    ("Niassa", "MOZ", "尼亚萨", []), ("Manica", "MOZ", "", []), ("Afungi", "MOZ", "", []),
    ("Mocimboa da Praia", "MOZ", "", ["Mocímboa"]), ("Montepuez", "MOZ", "", []), ("Balama", "MOZ", "", []),
    ("Rovuma", "MOZ", "鲁伍马", []),
    ("Luanda", "AGO", "罗安达", []), ("Windhoek", "NAM", "温得和克", []), ("Walvis Bay", "NAM", "鲸湾港", []),
    ("Lobito", "AGO", "洛比托", []), ("Benguela", "AGO", "本格拉", []), ("Cabinda", "AGO", "卡宾达", []),
    ("Soyo", "AGO", "索约", []), ("Namibe", "AGO", "纳米贝", ["Moçâmedes"]), ("Huambo", "AGO", "", []),
    ("Lubango", "AGO", "卢班戈", []), ("Malanje", "AGO", "马兰热", []), ("Saurimo", "AGO", "绍里木", []),
    ("Lunda Norte", "AGO", "北隆达", []), ("Lunda Sul", "AGO", "南隆达", []), ("Catoca", "AGO", "卡托卡", []),
    ("Cuanza Norte", "AGO", "北宽扎", ["Kwanza Norte"]), ("Cuanza Sul", "AGO", "南宽扎", ["Kwanza Sul"]),
    ("Brazzaville", "COG", "布拉柴维尔", []), ("Pointe-Noire", "COG", "黑角", ["Pointe Noire"]),
    ("Dolisie", "COG", "", []), ("Ouesso", "COG", "", []), ("Niari", "COG", "", []), ("Kouilou", "COG", "", []),
    ("Bouenza", "COG", "", []), ("Mfouati", "COG", "", []), ("Mayoko", "COG", "", []), ("Zanaga", "COG", "", []),
    ("San Pedro", "CIV", "圣佩德罗", ["San-Pédro"]), ("Yamoussoukro", "CIV", "亚穆苏克罗", []),
    ("Bouake", "CIV", "布瓦凯", []), ("Korhogo", "CIV", "科霍戈", []), ("Daloa", "CIV", "达洛亚", []),
    ("Grand-Bassam", "CIV", "大巴萨姆", ["Grand Bassam"]), ("Tongon", "CIV", "", []), ("Yaoure", "CIV", "", []),
    ("Harare", "ZWE", "哈拉雷", []), ("Kampala", "UGA", "坎帕拉", []), ("Dakar", "SEN", "达喀尔", []),
    ("Abidjan", "CIV", "阿比让", []), ("Bamako", "MLI", "巴马科", []), ("Conakry", "GIN", "科纳克里", []),
    ("Simandou", "GIN", "西芒杜", []), ("Kigali", "RWA", "基加利", []),
]
PLACE_COUNTRY = {key: iso for key, iso, _, _ in _PLACES}
PLACE_ZH = {key: zh or key for key, _, zh, _ in _PLACES}
PLACE_TERMS = {key: [key, *([zh] if zh else []), *names] for key, _, zh, names in _PLACES}

# ---------------------------------------------------------------- 行业
INDUSTRIES: dict[str, dict] = {
    "mining": {
        "zh": "矿业",
        "terms": ["矿山", "矿场", "矿区", "采矿", "矿业", "矿企", "矿权", "采石", "mine", "mining", "miner", "mineral",
                  "quarry", "quarrying", "minier", "minière", "orpaillage", "exploitation minière",
                  "mineração", "mineira", "mineiro*", "minério*", "minerais", "garimp*", "diamante*"],
        "segments": {
            "exploration": ("勘探", ["勘探", "探矿", "exploration", "drilling"]),
            "extraction": ("开采", ["开采", "采矿", "采石", "extraction", "open pit", "underground mine", "quarry"]),
            "processing": ("选矿", ["选矿", "选厂", "concentrator", "processing plant", "tailings", "尾矿"]),
            "smelting": ("冶炼", ["冶炼", "smelter", "refinery", "精炼"]),
            "trade": ("贸易", ["矿产贸易", "export of minerals", "mineral export", "traders"]),
        },
        "subtypes": {
            "copper": ("铜", ["铜", "copper", "cuivre", "cobre"]),
            "cobalt": ("钴", ["钴", "cobalt"]),
            "gold": ("金", ["金矿", "黄金", "gold", "ouro"]),
            "lithium": ("锂", ["锂", "lithium", "lítio"]),
            "quarry": ("采石", ["采石", "石料", "quarry", "quarrying", "pedreira"]),
        },
    },
    "agriculture": {
        "zh": "农业",
        "terms": ["农业", "种植", "农场", "养殖", "农产品", "farm", "farmer", "agricultur*", "plantation", "crop",
                  "harvest", "livestock", "horticultur*", "floricultur*", "agricole",
                  "agricultor*", "agrícola", "agropecuári*", "colheita", "pecuária",
                  "水稻", "杂交水稻", "可可", "腰果", "农机", "rice", "hybrid rice", "cocoa", "cacao", "cashew",
                  "agribusiness", "agro-industr*", "agritech", "irrigation", "riz", "cajou", "arroz", "cacau", "caju"],
        "segments": {
            "planting": ("种植", ["种植", "plantation", "farm", "crop"]),
            "livestock": ("养殖", ["养殖", "livestock", "poultry", "cattle"]),
            "processing": ("加工", ["农产品加工", "processing", "agro-processing"]),
            "machinery": ("农机", ["农机", "tractor", "farm machinery"]),
            "seeds": ("种业", ["种业", "种子", "杂交水稻", "育种", "seed", "seeds", "hybrid rice", "semences", "sementes"]),
            "irrigation": ("灌溉", ["灌溉", "水利", "irrigation", "irrigação", "irrigué*"]),
        },
        "subtypes": {
            "coffee": ("咖啡", ["咖啡", "coffee", "café"]),
            "rubber": ("天然橡胶", ["橡胶", "rubber"]),
            "cotton": ("籽棉", ["棉花", "籽棉", "cotton"]),
            "flower": ("花卉", ["花卉", "鲜花", "flower", "floricultur*", "horticultur*", "rose"]),
            "rice": ("水稻", ["水稻", "稻米", "杂交水稻", "rice", "paddy", "riz", "arroz"]),
            "cocoa": ("可可", ["可可", "cocoa", "cacao", "cacau"]),
            "cashew": ("腰果", ["腰果", "cashew", "cajou", "caju"]),
        },
    },
    "energy": {
        "zh": "能源",
        "terms": ["能源", "石油", "油气", "天然气", "电力", "电站", "光伏", "水电", "风电", "oil", "gas", "petroleum",
                  "crude", "refinery", "power plant", "power station", "electricity", "solar", "wind farm",
                  "hydropower", "hydroelectric", "pétrole", "électricité", "énergie",
                  "petróleo", "petrolífer*", "electricidade", "eletricidade", "energia", "hidroeléctrica",
                  "hidrelétrica"],
        "segments": {
            "oil_gas": ("油气", ["石油", "油气", "天然气", "oil", "gas", "petroleum", "crude", "LNG"]),
            "power": ("电力", ["电力", "电站", "电网", "power plant", "electricity", "grid"]),
            "renewables": ("新能源", ["光伏", "风电", "新能源", "水电", "储能", "绿氢", "solar", "wind farm", "wind power",
                                      "renewable*", "hydropower", "hydroelectric", "geothermal", "battery storage",
                                      "green hydrogen", "mini-grid*", "énergies renouvelables", "énergie solaire",
                                      "energia solar", "energias renováveis", "eólica"]),
        },
        # 细分品类：其中光伏、风电、水电、地热、储能、绿氢算「绿色能源」（focus.py）
        "subtypes": {
            "solar": ("光伏", ["光伏", "太阳能", "solar", "photovoltaic", "PV plant", "solaire", "fotovoltaic*"]),
            "wind": ("风电", ["风电", "风力发电", "wind farm", "wind power", "wind turbine*", "éolien*", "eólic*"]),
            "hydro": ("水电", ["水电", "水电站", "hydropower", "hydroelectric", "dam", "hydroélectri*", "hidroeléctric*",
                              "hidrelétric*"]),
            "geothermal": ("地热", ["地热", "geothermal", "géothermi*", "geotérmic*"]),
            "storage": ("储能", ["储能", "电池储能", "battery storage", "energy storage", "BESS"]),
            "hydrogen": ("绿氢", ["绿氢", "氢能", "green hydrogen", "hydrogène vert", "hidrogénio verde", "hidrogênio verde"]),
            "oil_gas": ("油气", ["石油", "天然气", "油田", "oil field", "crude", "LNG", "pétrole", "petróleo"]),
        },
    },
    "infrastructure": {
        "zh": "基建",
        "terms": ["基建", "基础设施", "铁路", "公路", "港口", "桥梁", "工程项目", "园区", "railway", "railroad", "highway",
                  "expressway", "bridge", "port", "infrastructure", "SGR", "airport", "construction project",
                  "industrial park", "special economic zone", "infrastructure",
                  "infraestrutura*", "infra-estrutura*", "caminho de ferro", "ferrovia*", "aeroporto*", "portuári*",
                  "obras públicas", "zona económica especial"],
        "segments": {
            "transport": ("交通", ["铁路", "公路", "港口", "机场", "railway", "highway", "port", "airport", "SGR"]),
            "municipal": ("市政", ["市政", "水务", "供水", "water supply", "sewage", "municipal"]),
            "park": ("园区", ["园区", "经济特区", "industrial park", "special economic zone", "SEZ"]),
        },
        "subtypes": {},
    },
    "manufacturing": {
        "zh": "制造",
        "terms": ["制造", "工厂", "服装厂", "纺织", "水泥", "建材", "钢厂", "factory", "manufactur*", "garment",
                  "textile", "cement", "steel mill", "assembly plant", "usine",
                  "fábrica*", "cimento", "cimenteira", "têxtil", "indústria transformadora"],
        "segments": {
            "building_materials": ("建材", ["水泥", "建材", "陶瓷", "cement", "ceramic", "steel"]),
            "light_industry": ("轻工", ["服装", "纺织", "鞋", "garment", "textile", "apparel"]),
            "equipment": ("装备", ["装备", "设备制造", "assembly plant", "equipment"]),
        },
        "subtypes": {},
    },
    # 以下三个产业来自《湖南省对非经贸合作三年行动计划（2026—2028年）》的 6 大优势产业（见 focus.py）。
    # 不收「car」「vehicle」这类泛词：车辆遇袭、交通事故的报道会被误标成汽车产业。
    "automotive": {
        "zh": "汽车及零部件",
        "terms": ["汽车产业", "汽车工业", "汽车组装", "汽车制造", "整车", "汽车零部件", "新能源汽车", "电动汽车", "汽车出口",
                  "automotive", "auto parts", "automaker*", "carmaker*", "car assembly", "vehicle assembly",
                  "car manufactur*", "vehicle manufactur*", "car plant", "electric vehicle*", "motor industry",
                  "industrie automobile", "constructeur automobile", "assemblage automobile", "véhicules électriques",
                  "pièces automobiles", "indústria automóvel", "indústria automotiva", "montagem de veículos",
                  "veículos eléctricos", "veículos elétricos", "peças automóveis"],
        "segments": {
            "assembly": ("整车组装", ["整车", "汽车组装", "car assembly", "vehicle assembly", "assembly plant",
                                     "assemblage", "montagem"]),
            "parts": ("零部件", ["零部件", "auto parts", "components", "tyres", "tires", "pièces", "peças"]),
            "ev": ("新能源车", ["新能源汽车", "电动汽车", "electric vehicle*", "EV", "e-mobility", "véhicules électriques"]),
            "trade": ("汽车贸易", ["汽车进口", "汽车出口", "vehicle import*", "car import*", "used car*", "dealership"]),
        },
        "subtypes": {},
    },
    "medical_devices": {
        "zh": "医疗器械",
        "terms": ["医疗器械", "医疗设备", "医疗耗材", "医用耗材", "体外诊断", "检测试剂", "medical device*",
                  "medical equipment", "medical supplies", "hospital equipment", "diagnostic equipment",
                  "diagnostic kit*", "test kit*", "dispositifs médicaux", "équipements médicaux", "matériel médical",
                  "dispositivos médicos", "equipamentos médicos", "equipamento hospitalar", "material médico"],
        "segments": {
            "equipment": ("医疗设备", ["医疗设备", "medical equipment", "hospital equipment", "imaging", "équipements médicaux",
                                      "equipamentos médicos"]),
            "consumables": ("耗材", ["耗材", "consumables", "syringe*", "gloves", "medical supplies"]),
            "diagnostics": ("诊断", ["体外诊断", "检测试剂", "diagnostic*", "test kit*", "laboratory"]),
            "procurement": ("医疗采购", ["卫生部采购", "medical procurement", "health ministry tender", "central medical store*"]),
        },
        "subtypes": {},
    },
    "construction_machinery": {
        "zh": "工程机械",
        "terms": ["工程机械", "挖掘机", "装载机", "起重机", "推土机", "压路机", "矿山机械", "盾构机", "三一重工", "中联重科",
                  "徐工", "柳工", "山推", "山河智能", "铁建重工", "construction machinery", "construction equipment",
                  "heavy equipment", "earthmoving", "earth-moving", "excavator*", "bulldozer*", "wheel loader*",
                  "road roller*", "mobile crane*", "tower crane*", "mining equipment", "tunnel boring machine*",
                  "Sany", "Zoomlion", "XCMG", "LiuGong", "Shantui", "Caterpillar", "Komatsu",
                  "engins de chantier", "engins de construction", "pelleteuse*", "niveleuse*",
                  "máquinas de construção", "equipamento pesado", "equipamentos pesados", "escavadora*",
                  "retroescavadora*"],
        "segments": {
            "earthmoving": ("土方机械", ["挖掘机", "装载机", "推土机", "excavator*", "bulldozer*", "wheel loader*", "earthmoving"]),
            "lifting": ("起重机械", ["起重机", "crane*", "grue*", "guindaste*"]),
            "road": ("路面机械", ["压路机", "摊铺机", "road roller*", "paver*", "asphalt"]),
            "mining_equipment": ("矿山机械", ["矿山机械", "mining equipment", "haul truck*", "drill rig*"]),
            "aftermarket": ("租赁与后市场", ["租赁", "配件", "售后", "rental", "leasing", "spare parts", "dealer*"]),
        },
        "subtypes": {},
    },
}
INDUSTRY_ZH = {k: v["zh"] for k, v in INDUSTRIES.items()} | {"other": "其他"}

# ---------------------------------------------------------------- 风险标签
RISK_TAGS: dict[str, tuple[str, list[str]]] = {
    "public_security": ("公共安全", [
        "袭击", "绑架", "武装", "枪击", "遇害", "身亡", "抢劫", "恐怖", "叛军", "民兵", "人质", "爆炸",
        "attack*", "gunmen", "armed", "militia*", "rebel*", "kidnap*", "abduct*", "killed", "killing", "bandit*",
        "insurgen*", "terror*", "explosion", "shooting", "robbery", "hostage*", "massacre",
        "attaque*", "enlèvement", "enlevé*", "tué*", "rebelles", "miliciens", "hommes armés",
        "ataque*", "rapto", "raptad*", "sequestro", "sequestrad*", "homens armados", "milícia*", "assalt*",
        "morto", "morta", "explosão", "refém", "reféns"]),
    "eco_compliance": ("生态合规", [
        "污染", "粉尘", "噪音", "环保", "环评", "泄漏", "有毒", "排放超标",
        "pollut*", "dust", "noise", "environmental", "NEMA", "toxic", "spill", "contaminat*", "deforestation",
        "environmental impact assessment", "environnement*",
        "polui*", "poeira", "ambiental", "ambientais", "derrame*", "contamina*", "desfloresta*", "desmatamento"]),
    "legal": ("法律合规", [
        "法院", "诉讼", "起诉", "禁令", "保全令", "罚款", "判决", "逮捕", "非法", "无证", "调查",
        "court", "lawsuit", "sued", "injunction", "ruling", "judge", "fined", "penalt*", "prosecut*", "arrest*",
        "illegal", "unlicensed", "investigation", "tribunal", "amende*", "procès",
        "julgamento", "detid*", "detenção", "multa", "multad*", "ilegal", "ilegais", "condenad*", "arguid*",
        "inquérito"]),
    "cyber": ("网络安全", [
        "勒索软件", "网络攻击", "黑客", "数据泄露", "恶意程序",
        "ransomware", "cyber*", "hacker*", "hacked", "malware", "data breach", "cyberattaque*",
        "ciberataque*", "ataque informático", "ataques informáticos", "fuga de dados"]),
    "supply_chain": ("供应链", [
        "港口拥堵", "短缺", "封锁", "物流", "延误", "断供", "出口禁令", "通关", "口岸关闭",
        "port congestion", "shortage*", "blockade", "border closure", "logistics", "shipment delay*", "delay*",
        "export ban", "supply chain", "pénurie*",
        "escassez", "falta de combustível", "bloqueio*", "logística", "atraso*", "proibição de exportação"]),
    "finance_fx": ("融资与汇率", [
        "汇率", "贬值", "外汇", "通胀", "债务违约", "利率", "回款",
        "currency", "devaluation", "exchange rate", "forex", "inflation", "debt default", "interest rate",
        "kwacha", "naira", "cedi", "dévaluation",
        "câmbio", "desvaloriza*", "inflação", "divisas", "taxa de juro", "incumprimento"]),
    "labor_community": ("劳工与社区", [
        "抗议", "示威", "居民", "社区", "罢工", "工人", "劳工", "工会", "欠薪", "裁员", "土地纠纷",
        "protest*", "demonstrat*", "residents", "community", "strike", "workers", "labour", "labor", "union*",
        "wage*", "layoff*", "manifestation*", "grève*", "communauté*",
        "protesto*", "manifestação", "manifestações", "moradores", "comunidade*", "trabalhadores", "sindicato*",
        "salário*", "despedimento*", "reassentamento"]),
    "policy": ("政策监管", [
        "暂停", "禁止", "新规", "法规", "征税", "特许权使用费", "矿业法", "许可证", "吊销", "国有化",
        "ban", "banned", "suspend*", "regulation*", "new law", "royalt*", "mining code", "licen?e revoked",
        "permit", "permitting", "moratorium", "nationali?ation", "code minier", "redevance*",
        "proibi*", "suspens*", "nova lei", "regulamento*", "decreto*", "nacionaliza*", "moratória", "revoga*",
        "código mineiro", "lei de minas"]),
}
RISK_TAG_ZH = {k: v[0] for k, v in RISK_TAGS.items()}

# ---------------------------------------------------------------- 机会类型
OPPORTUNITY_TYPES: dict[str, tuple[str, list[str]]] = {
    "policy_incentive": ("政策利好", [
        "税收减免", "免税", "补贴", "优惠政策", "税收优惠", "tax exemption", "tax holiday", "tax incentive*",
        "duty waiver", "subsid*", "incentive package", "exonération*",
        "isenção fiscal", "isenções fiscais", "incentivos fiscais", "benefícios fiscais"]),
    "market": ("市场机会", [
        "招标", "投标", "中标", "招商", "矿权出让", "tender*", "invitation to bid", "request for proposal*",
        "bidding", "concession award*", "licensing round", "appel d'offres", "appels d'offres",
        "concurso público", "concursos públicos", "concurso internacional", "licitação", "licitações"]),
    "finance": ("资金合作", [
        "产业基金", "优惠贷款", "信用保险", "融资合作", "investment fund", "concessional loan*", "credit insurance",
        "export credit", "co-financing", "financing agreement"]),
    # 以下三类只认具体项目层面的动作；泛泛的合作备忘录、外交表态不算机会
    "partnership": ("合作签约", [
        "签署合作协议", "签约仪式", "合资公司", "成立合资", "joint venture", "signed an agreement", "signs agreement",
        "signed a deal", "offtake agreement", "EPC contract", "accord de partenariat", "coentreprise",
        "acordo de parceria", "parceria público-privada"]),
    "project_pipeline": ("新项目规划", [
        "立项", "可行性研究", "可研", "开工仪式", "奠基", "扩建项目", "feasibility study", "groundbreaking",
        "ground-breaking", "project pipeline", "expansion project", "étude de faisabilité", "pose de la première pierre",
        "estudo de viabilidade", "lançamento da primeira pedra"]),
    "privatization": ("私有化与特许经营", [
        "私有化", "特许经营", "资产出售", "股权出售", "PPP", "privatisation", "privatization", "concession agreement",
        "public-private partnership", "asset sale", "stake sale", "privatisation partielle", "privatização",
        "concessão"]),
}
OPPORTUNITY_ZH = {k: v[0] for k, v in OPPORTUNITY_TYPES.items()}
# 机会所处阶段（大模型从报道里判断，规则打标不填）
OPPORTUNITY_STAGE_ZH = {"announced": "意向 / 宣布", "tendering": "招标 / 征集中", "signed": "已签约",
                        "awarded": "已授标 / 获批", "implementing": "实施中"}

# ---------------------------------------------------------------- 影响机制（与项目依赖的 mechanism 对应）
MECHANISMS: dict[str, tuple[str, list[str]]] = {
    "aviation": ("航空运输", ["机场", "航班", "空管", "航空", "airport", "airline*", "flight*", "air traffic", "aviation",
                           "ATNS", "aéroport", "aeroporto*", "voo"]),
    "port": ("港口航运", ["港口", "码头", "航运", "port", "harbour", "harbor", "vessel*", "shipping", "berth",
                       "portuári*", "navio*"]),
    "power": ("电力供应", ["停电", "限电", "电网", "供电", "power outage*", "load~shedding", "blackout*",
                        "grid", "power cut*", "délestage*", "corte de energia", "cortes de energia", "apagão",
                        "apagões", "rede eléctrica", "rede elétrica"]),
    "road": ("道路通行", ["公路", "道路", "路障", "口岸", "卡车", "road*", "highway", "roadblock*", "border crossing",
                       "truck*", "lorr*", "estrada*", "camião", "camiões"]),
    "rail": ("铁路运输", ["铁路", "火车", "railway", "railroad", "train*", "SGR", "TAZARA", "caminho de ferro",
                       "caminhos de ferro", "ferrovia*", "comboio*"]),
    "water": ("用水", ["用水", "取水", "干旱", "水源", "water permit", "drought", "water shortage", "water supply",
                     "falta de água", "abastecimento de água"]),
}
MECHANISM_ZH = {k: v[0] for k, v in MECHANISMS.items()}

# ---------------------------------------------------------------- 非洲以外的地名
# 本地媒体也转发国际新闻。文中非洲以外的地名明显占多数时，不套用信源的默认国家。
FOREIGN_TERMS = [
    "United States", "U.S.", "USA", "America", "American", "New York", "Washington", "Trump", "Germany", "German",
    "Berlin", "Britain", "British", "London", "Russia", "Russian", "Moscow", "Ukraine", "Ukrainian", "Kyiv",
    "Israel", "Israeli", "Gaza", "Iran", "Iranian", "India", "Indian", "Japan", "Brazil", "Mexico", "Canada",
    "Australia", "Europe", "European Union", "Paris", "Beijing", "美国", "德国", "英国", "俄罗斯", "乌克兰",
    "以色列", "加沙", "伊朗", "日本", "印度", "欧洲", "巴西", "加拿大", "澳大利亚",
    "États-Unis", "France", "Allemagne", "Royaume-Uni", "Russie", "Union européenne",
    "Estados Unidos", "EUA", "Brasil", "Portugal", "Lisboa", "Ucrânia", "Europa", "União Europeia", "Reino Unido",
]

# ---------------------------------------------------------------- 涉中资、机构
CHINA_TERMS = ["中国", "中资", "华人", "华资", "中企", "中国公民", "中方", "华商", "Chinese", "China", "Sino-*",
               "chinois*", "Chine", "chines*"]

ORGANIZATIONS: dict[str, list[str]] = {
    # 中资企业
    "CMOC": ["CMOC", "洛阳钼业", "China Molybdenum"], "Zijin Mining": ["Zijin", "紫金矿业"],
    "China Railway": ["China Railway", "中国中铁", "中铁", "CREC", "CRCC", "中国铁建"],
    "CCCC": ["CCCC", "中国交建", "中交", "China Communications Construction"],
    "CRBC": ["CRBC", "中国路桥", "China Road and Bridge"], "CHEC": ["CHEC", "中国港湾", "China Harbour"],
    "PowerChina": ["PowerChina", "中国电建", "Sinohydro", "中国水电"], "CNMC": ["CNMC", "中国有色", "中色"],
    "Huayou Cobalt": ["Huayou", "华友钴业"], "MMG": ["MMG", "五矿资源"], "Jinchuan": ["Jinchuan", "金川集团"],
    "Ganfeng": ["Ganfeng", "赣锋锂业"], "Tsingshan": ["Tsingshan", "青山控股"], "Sinoma": ["Sinoma", "中材"],
    "CNPC": ["CNPC", "中国石油", "中石油"], "Sinopec": ["Sinopec", "中国石化", "中石化"], "CNOOC": ["CNOOC", "中海油"],
    # 武装组织（报道提及 ≠ 已证实实施）
    "CODECO": ["CODECO"], "M23": ["M23"], "ADF": ["ADF", "Allied Democratic Forces"], "al-Shabaab": ["al-Shabaab", "青年党"],
    "ISWAP": ["ISWAP"], "Boko Haram": ["Boko Haram", "博科圣地"], "JNIM": ["JNIM"],
    # 监管与公共机构
    "NEMA": ["NEMA", "National Environment Management Authority"], "ATNS": ["ATNS", "Air Traffic and Navigation Services"],
    "ZESCO": ["ZESCO"], "SNEL": ["SNEL"], "Gécamines": ["Gécamines", "Gecamines"], "MONUSCO": ["MONUSCO", "联刚稳定团"],
    # 泛非金融机构：机会信号里常见，多语言写法统一，便于跨国、跨语言聚类
    "Afreximbank": ["Afreximbank", "African Export-Import Bank", "Banque africaine d'import-export", "非洲进出口银行"],
    "Africa Energy Bank": ["Africa Energy Bank", "African Energy Bank", "Banque africaine de l'énergie", "非洲能源银行"],
    "APPO": ["APPO", "African Petroleum Producers' Organisation", "African Petroleum Producers Organization",
             "非洲石油生产国组织"],
    # 法文缩写 BAD 会撞上英文单词 bad，不收
    "AfDB": ["AfDB", "African Development Bank", "Banque africaine de développement", "非洲开发银行"],
    "AFC": ["Africa Finance Corporation", "非洲金融公司"],
}

# ---------------------------------------------------------------- 严重度
SEVERITY_HIGH = ["遇害", "死亡", "身亡", "绑架", "袭击", "爆炸", "人质", "屠杀", "killed", "dead", "death*", "kidnap*",
                 "abduct*", "attack*", "hostage*", "explosion", "massacre", "tué*", "morts", "enlèvement", "attaque*",
                 "morto", "morta", "ataque*", "rapto", "raptad*", "sequestro", "explosão", "refém", "reféns"]
SEVERITY_MEDIUM = ["抗议", "罢工", "停工", "停产", "叫停", "禁令", "保全令", "罚款", "勒索软件", "暂停", "吊销",
                   "protest*", "strike", "suspend*", "shutdown", "shut down", "halt*", "injunction", "court", "fined",
                   "ban", "banned", "ransomware", "closure", "grève*", "suspension",
                   "protesto*", "manifestação", "manifestações", "paralisa*", "suspens*", "multa", "multad*"]

# ---------------------------------------------------------------- 界面用的中文名
DEPENDENCY_KIND_ZH = {"site": "作业地点", "route": "运输路线", "provider": "服务商", "contract": "合同对手方",
                      "port": "港口", "airport": "机场 / 航线", "power": "供电", "supplier": "供应商", "water": "用水"}
TIER_ZH = {"direct_verified": "已核实直接影响", "pending": "待核实", "indirect": "间接关联",
           "weak": "尚无直接项目关系", "rejected": "已驳回"}
SEVERITY_ZH = {"high": "高风险", "medium": "中风险", "watch": "关注"}
EVIDENCE_ZH = {"fact": "多信源 / 官方", "media_disclosure": "单一媒体披露", "analysis_hypothesis": "分析推断"}
DATA_STATUS_ZH = {"live": "实时采集", "verified_sample": "已核验样例", "prototype_demo": "原型演示数据"}
PROJECT_STATUS_ZH = {"operating": "在营", "construction": "在建", "prospect": "拟投"}
EVIDENCE_KIND_ZH = {"location": "具体地点", "route": "路线", "provider": "服务商", "contract": "合同关系",
                    "proximity": "空间相近（不计入升级条件）"}
ALERT_KIND_ZH = {"strong": "强提醒", "watch": "关注", "weak": "弱提醒", "opportunity": "机会匹配"}


def meta() -> dict:
    """前端用到的全部枚举和中文名。"""
    return {
        "countries": COUNTRY_ZH,
        "places": PLACE_ZH,
        "industries": {k: {"zh": v["zh"], "segments": {s: z for s, (z, _) in v["segments"].items()},
                           "subtypes": {s: z for s, (z, _) in v["subtypes"].items()}} for k, v in INDUSTRIES.items()}
        | {"other": {"zh": "其他", "segments": {}, "subtypes": {}}},
        "risk_tags": RISK_TAG_ZH,
        "opportunity_types": OPPORTUNITY_ZH,
        "opportunity_stages": OPPORTUNITY_STAGE_ZH,
        "mechanisms": MECHANISM_ZH,
        "dependency_kinds": DEPENDENCY_KIND_ZH,
        "tiers": TIER_ZH,
        "severity": SEVERITY_ZH,
        "evidence_levels": EVIDENCE_ZH,
        "data_status": DATA_STATUS_ZH,
        "project_status": PROJECT_STATUS_ZH,
        "evidence_kinds": EVIDENCE_KIND_ZH,
        "alert_kinds": ALERT_KIND_ZH,
        "source_kinds": {"rss": "RSS", "html": "列表页", "gdelt": "GDELT", "worldbank": "世界银行采购",
                         "newsdata": "NewsData.io"},
        "credibility": {"official": "官方", "mainstream": "主流媒体", "local": "地方媒体", "social": "社交 / 自媒体"},
    }


# ---------------------------------------------------------------- 匹配器
def normalize(text: str) -> str:
    """去重音、统一引号，让 Côte / Cote 这类写法都能命中。"""
    text = text.replace("’", "'").replace("‘", "'")
    decomposed = unicodedata.normalize("NFKD", text)
    return "".join(ch for ch in decomposed if not unicodedata.combining(ch))


_CJK = re.compile(r"[㐀-鿿]")


def _term_pattern(term: str) -> str:
    term = normalize(term)
    if _CJK.search(term):
        return re.escape(term)
    prefix = term.endswith("*")
    core = term.rstrip("*")
    # 词条里的 ? 表示单个任意字母（licen?e 同时匹配 licence / license），~ 表示可有可无的空格或连字符
    body = re.escape(core).replace(r"\?", "[a-z]").replace(r"\~", "[ -]?")
    tail = r"[a-z'-]*" if prefix else "s?"
    return rf"(?<![a-z0-9]){body}{tail}(?![a-z0-9])"


class TermMatcher:
    """把 {键: [词条]} 编译成一个正则，返回每次命中的键。同一位置取最长词条。"""

    def __init__(self, mapping: dict[str, list[str]]):
        entries = [(key, term) for key, terms in mapping.items() for term in terms if term]
        entries.sort(key=lambda e: len(e[1].rstrip("*")), reverse=True)
        self._keys = [key for key, _ in entries]
        alternation = "|".join(f"(?P<t{i}>{_term_pattern(term)})" for i, (_, term) in enumerate(entries))
        self._re = re.compile(alternation, re.IGNORECASE) if entries else None

    def find(self, text: str) -> list[str]:
        if not self._re or not text:
            return []
        return [self._keys[int(m.lastgroup[1:])] for m in self._re.finditer(normalize(text))]

    def matches(self, text: str) -> list[tuple[str, str]]:
        """[(键, 命中的原文)]，后台「试一试」用来解释为什么打上某个标签。"""
        if not self._re or not text:
            return []
        return [(self._keys[int(m.lastgroup[1:])], m.group()) for m in self._re.finditer(normalize(text))]

    def counts(self, text: str) -> dict[str, int]:
        out: dict[str, int] = {}
        for key in self.find(text):
            out[key] = out.get(key, 0) + 1
        return out


def _compile() -> None:
    """按当前生效的词典编译全部匹配器。调用方都在用时再取 tx.GEO 等，所以重编译后立即生效。"""
    global GEO, FOREIGN, INDUSTRY, SEGMENTS, SUBTYPES, RISK, OPPORTUNITY, MECHANISM, CHINA, ORGS, SEVERITY
    # 国家和地名放进同一个匹配器，保证「Niger Delta」先于「Niger」、「南苏丹」先于「苏丹」。
    GEO = TermMatcher({f"c:{k}": v for k, v in COUNTRY_TERMS.items()} | {f"p:{k}": v for k, v in PLACE_TERMS.items()}
                      | {f"a:{k}": v for k, v in AMBIGUOUS_TERMS.items()})
    FOREIGN = TermMatcher({"foreign": FOREIGN_TERMS})
    INDUSTRY = TermMatcher({k: v["terms"] for k, v in INDUSTRIES.items()})
    SEGMENTS = {k: TermMatcher({s: t for s, (_, t) in v["segments"].items()}) for k, v in INDUSTRIES.items()}
    SUBTYPES = {k: TermMatcher({s: t for s, (_, t) in v["subtypes"].items()}) for k, v in INDUSTRIES.items()}
    RISK = TermMatcher({k: v[1] for k, v in RISK_TAGS.items()})
    OPPORTUNITY = TermMatcher({k: v[1] for k, v in OPPORTUNITY_TYPES.items()})
    MECHANISM = TermMatcher({k: v[1] for k, v in MECHANISMS.items()})
    CHINA = TermMatcher({"china": CHINA_TERMS})
    ORGS = TermMatcher(ORGANIZATIONS)
    SEVERITY = TermMatcher({"high": SEVERITY_HIGH, "medium": SEVERITY_MEDIUM})


_compile()

# ---------------------------------------------------------------- 后台在线编辑（代码默认值 + 数据库覆盖）
# 后台只改关键词，不增删标签类别（类别和大模型的输出格式、界面文案绑定）。地名、机构可以新增条目。
_EDITABLE = ("COUNTRY_TERMS", "PLACE_COUNTRY", "PLACE_ZH", "PLACE_TERMS", "INDUSTRIES", "RISK_TAGS",
             "OPPORTUNITY_TYPES", "MECHANISMS", "CHINA_TERMS", "ORGANIZATIONS", "SEVERITY_HIGH", "SEVERITY_MEDIUM",
             "FOREIGN_TERMS")
DEFAULTS = copy.deepcopy({name: globals()[name] for name in _EDITABLE})
VERSION = 0  # 每次重编译加一，依赖词典的缓存据此失效


def merge_terms(default: list[str], added: list[str], removed: list[str]) -> list[str]:
    removed_set = {t.lower() for t in removed}
    kept = [t for t in default if t.lower() not in removed_set]
    known = {t.lower() for t in kept}
    return kept + [t for t in added if t.lower() not in known]


def validate_term(term: str) -> str:
    """后台录入的词条：去空白、限制长度、确认能编译成正则。"""
    term = (term or "").strip()
    core = term.rstrip("*")
    if not core:
        raise ValueError("词条不能为空")
    if len(term) > 60:
        raise ValueError(f"词条太长（最多 60 个字符）：{term[:20]}…")
    if not _CJK.search(core) and len(core) < 2:
        raise ValueError(f"英文 / 法文词条至少 2 个字母：{term}")
    try:
        re.compile(_term_pattern(term))
    except re.error as exc:
        raise ValueError(f"词条写法有误：{term}（{exc}）") from None
    return term


_TUPLE_GROUPS = {"risk_tag": "RISK_TAGS", "opportunity": "OPPORTUNITY_TYPES", "mechanism": "MECHANISMS"}
_LIST_GROUPS = {"china": "CHINA_TERMS", "foreign": "FOREIGN_TERMS"}


def _apply_one(data: dict, row: dict) -> None:
    group, key = row["group"], row["key"]
    added, removed, meta = row.get("added") or [], row.get("removed") or [], row.get("meta") or {}
    if group in _TUPLE_GROUPS:
        table = data[_TUPLE_GROUPS[group]]
        if key in table:
            zh, terms = table[key]
            table[key] = (zh, merge_terms(terms, added, removed))
    elif group in _LIST_GROUPS:
        name = _LIST_GROUPS[group]
        data[name] = merge_terms(data[name], added, removed)
    elif group == "severity" and key in ("high", "medium"):
        name = "SEVERITY_HIGH" if key == "high" else "SEVERITY_MEDIUM"
        data[name] = merge_terms(data[name], added, removed)
    elif group == "industry" and key in data["INDUSTRIES"]:
        ind = data["INDUSTRIES"][key]
        ind["terms"] = merge_terms(ind["terms"], added, removed)
    elif group in ("segment", "subtype") and "." in key:
        ind, sub = key.split(".", 1)
        field = data["INDUSTRIES"].get(ind, {}).get("segments" if group == "segment" else "subtypes", {})
        if sub in field:
            zh, terms = field[sub]
            field[sub] = (zh, merge_terms(terms, added, removed))
    elif group == "country" and key in data["COUNTRY_TERMS"]:
        data["COUNTRY_TERMS"][key] = merge_terms(data["COUNTRY_TERMS"][key], added, removed)
    elif group == "org":
        data["ORGANIZATIONS"][key] = merge_terms(data["ORGANIZATIONS"].get(key, []), added, removed)
    elif group == "place":
        if key in data["PLACE_TERMS"]:
            data["PLACE_TERMS"][key] = merge_terms(data["PLACE_TERMS"][key], added, removed)
        elif meta.get("country") in COUNTRY_ZH:  # 新增地名
            zh = (meta.get("zh") or "").strip()
            data["PLACE_TERMS"][key] = merge_terms([key, *([zh] if zh else [])], added, removed)
            data["PLACE_COUNTRY"][key] = meta["country"]
            data["PLACE_ZH"][key] = zh or key


def apply_overrides(rows: list[dict]) -> None:
    """用代码默认值叠加后台的改动，替换模块里的词典并重编译匹配器。rows 为空即恢复默认。"""
    global VERSION
    data = copy.deepcopy(DEFAULTS)
    for row in rows:
        _apply_one(data, row)
    globals().update(data)
    _compile()
    VERSION += 1
