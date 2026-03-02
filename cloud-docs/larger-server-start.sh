sudo mkdir -p /mnt/ssd1
sudo mkfs.ext4 -m 0 -F -E lazy_itable_init=0,lazy_journal_init=0 /dev/nvme1n1 
sudo mount -o discard,defaults /dev/nvme1n1 /mnt/ssd1
sudo chmod o+rwx /mnt/ssd1

sudo mkdir -p /mnt/ssd2
sudo mkfs.ext4 -m 0 -F -E lazy_itable_init=0,lazy_journal_init=0 /dev/nvme2n1 
sudo mount -o discard,defaults /dev/nvme2n1 /mnt/ssd2
sudo chmod o+rwx /mnt/ssd2

sudo mkdir -p /mnt/ssd3
sudo mkfs.ext4 -m 0 -F -E lazy_itable_init=0,lazy_journal_init=0 /dev/nvme3n1 
sudo mount -o discard,defaults /dev/nvme3n1 /mnt/ssd3
sudo chmod o+rwx /mnt/ssd3

sudo mkdir -p /mnt/ssd4
sudo mkfs.ext4 -m 0 -F -E lazy_itable_init=0,lazy_journal_init=0 /dev/nvme4n1 
sudo mount -o discard,defaults /dev/nvme4n1 /mnt/ssd4
sudo chmod o+rwx /mnt/ssd4

mkdir -p /mnt/ssd1/maps_450
cd /mnt/ssd1/maps_450
gcloud storage cp gs://tpadf_metadata_1/maps_450/* .

mkdir -p /mnt/ssd2/index_450
gcloud storage cp gs://tpadf_metadata_1/index_450_2/bigram.data /mnt/ssd2/index_450/.
gcloud storage cp gs://tpadf_metadata_1/index_450_2/unigram.data /mnt/ssd2/index_450/.
gcloud storage cp gs://tpadf_metadata_1/index_450_2/*.starts /mnt/ssd2/index_450/.
gcloud storage cp gs://tpadf_metadata_1/index_450_2/*.skips /mnt/ssd2/index_450/.
gcloud storage cp gs://tpadf_metadata_1/index_450_2/*.offsets /mnt/ssd2/index_450/.
gcloud storage cp gs://tpadf_metadata_1/index_450_2/sequences.txt /mnt/ssd2/index_450/.
gcloud storage cp gs://tpadf_metadata_1/index_450_2/seq_offsets.bin /mnt/ssd2/index_450/.
gcloud storage cp gs://tpadf_metadata_1/index_450_2/proteins.tsv /mnt/ssd2/index_450/.

mkdir -p /mnt/ssd3/index_450
gcloud storage cp gs://tpadf_metadata_1/index_450_2/trigram.data /mnt/ssd3/index_450/.
ln -s /mnt/ssd3/index_450/trigram.data /mnt/ssd2/index_450/.

mkdir -p /mnt/ssd4/index_450
gcloud storage cp gs://tpadf_metadata_1/index_450_2/fourgram.data /mnt/ssd4/index_450/.
ln -s /mnt/ssd4/index_450/fourgram.data /mnt/ssd2/index_450/.