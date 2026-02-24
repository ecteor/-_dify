🛡️ SafeIntel 安全生产情报中心 v1.0

[简介]
本软件用于自动化采集、清洗安全生产事故报告，并同步至 Dify 知识库。

[如何运行]

确保电脑已安装 Python (推荐 3.10 或 3.11 版本)。

直接双击文件夹中的 "启动情报中心.bat"。

等待初始化完成后，浏览器会自动打开控制台。

[初次配置]

启动后，在左侧边栏输入您的 Dify API Key 和 Dataset ID。

配置会自动保存，下次无需输入。

[文件说明]

app.py: 主程序界面

dongguan_safety_spider_v4.py: 采集爬虫

etl_processor.py: 数据清洗工具

dify_sync_daemon.py: 同步工具

accident_reports_md/: 存放采集到的原始数据

processed_knowledge_base/: 存放清洗后的数据

[常见问题]
Q: 启动时闪退怎么办？
A: 请右键 "启动情报中心.bat" 选择 "编辑"，在最后一行加个 "pause"，再次运行查看报错信息。

Q: 爬虫不工作？
A: 请检查是否开启了 VPN，有时网络波动会导致连接超时。